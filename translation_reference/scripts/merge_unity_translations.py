#!/usr/bin/env python3
"""Merge hand-written EN translations into a XUnity-compatible mapping file.

Reads the extractor's `todo.json` inventory plus one or more `en_part*.tsv`
files (id<TAB>english, with `<BR>` standing in for a real newline), then emits:

  * `translation_map.json`  - { jp: en } for review / diffing
  * `manual_translations.txt` - XUnity.AutoTranslator `jp=en` lines
  * `translation_report.csv` - one auditable row per source string

Any id missing from the TSV files, and any EN that is empty or identical to the
source, is reported rather than silently dropped.

Usage:
    python translation_reference/scripts/merge_unity_translations.py \
        reports/unity_assets/<jogo>
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

# The TSV sources are hand-written, so line breaks arrive as a literal <BR>
# marker or as a real newline. Both fold to a real newline.
#
# A literal two-character `\n` is deliberately NOT folded: some source strings
# (ids 118, 119, 263, 315, 321) contain backslash-n as visible text, so the
# translation has to reproduce those two characters byte for byte.
PLACEHOLDER_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)

# Full-width leftovers that would look out of place in an English UI.
# U+30FB (katakana middle dot) is deliberately absent: in this game it is used as
# a leading bullet in credits lines such as "・Scene1のエロ漫画のイラスト", and
# rewriting it to " / " would happen before the bullet is stripped.
PUNCT_MAP = str.maketrans({
    "\uff08": "(", "\uff09": ")",
    "\u3001": ",", "\u3002": ".", "\uff1a": ":", "\uff1b": ";",
    "\uff5e": "~", "\uff5c": "|",
    "\u301c": "~", "\u300c": '"', "\u300d": '"',
    "\u300e": '"', "\u300f": '"', "\u2019": "'", "\u201c": '"', "\u201d": '"',
})

LEADING_BULLET_RE = re.compile(r"^(?:[\u2022\u30fb\u25cf\u25e6]|\u30fb)\s*")


def unescape_xunity(text: str) -> str:
    """Inverse of `escape_xunity`, used by the verifier's round-trip check.

    Mirrors the decode half of `TextHelper.ReadTranslationLineAndDecode` in
    `XUnity.AutoTranslator.Plugin.Core/Utilities/TextHelper.cs` (repo
    bbepis/XUnity.AutoTranslator, master), restricted to the escapes
    `escape_xunity` can emit: `\\n`, `\\r`, `\\\\` and `\\=`.

    Two deliberate departures from the plugin's reader, both unreachable in
    practice because `escape_xunity` never emits the input they need:

    * unknown escape -> the plugin appends `\\` plus the offending char; this
      function appends only the `\\` and lets the next iteration copy the char.
      Same output, because a non-special char is copied verbatim either way.
    * a lone trailing `\\` -> the plugin sets its escape flag and drops the
      backslash when the line ends; this function keeps it. Again unreachable:
      every backslash is doubled on the way in, so a lone trailing one cannot
      survive escaping.
    """
    out: list[str] = []
    i = 0
    while i < len(text):
        if text[i] == "\\" and i + 1 < len(text):
            if text[i + 1] == "n":
                out.append("\n")
                i += 2
                continue
            if text[i + 1] == "\\":
                out.append("\\")
                i += 2
                continue
            if text[i + 1] == "r":
                out.append("\r")
                i += 2
                continue
            if text[i + 1] == "=":
                out.append("=")
                i += 2
                continue
        out.append(text[i])
        i += 1
    return "".join(out)


def escape_xunity(text: str) -> str:
    """Collapse a multi-line string into one `key=value` record.

    `manual_translations.txt` is line-oriented: one `original=translated` pair per
    line. A source string that itself contains a newline would otherwise be split
    across two records and silently parsed as a truncated key plus a garbage
    translation, so real line breaks become the two-character `\\n` escape here and
    are reversed by the loader. Carriage returns are dropped for the same reason.

    The escape must be unambiguous: a source string that already contains a
    literal backslash followed by 'n' (ids 100, 101, 245, 297, 303) is
    backslash-escaped first, so it can never collide with a real line break.

    A bare carriage return is preserved as `\\r` rather than folded into `\\n`, so
    that escaping stays a pure byte-for-byte round trip. Only the CRLF pair is
    collapsed, because a CR left in a line-oriented file would be read back as
    part of the next record.

    `'='` becomes `\\=` on BOTH sides of the record. The reader is
    `TextHelper.ReadTranslationLineAndDecode` in
    `XUnity.AutoTranslator.Plugin.Core/Utilities/TextHelper.cs` (repo
    bbepis/XUnity.AutoTranslator, master): the first bare `'='` ends the key and
    a line carrying a second one is thrown away whole (`if(lidx > 1) return
    null;`). So a bare `'='` inside the text is fatal for the entire record, and
    TMP rich text carries exactly that -- `<size=130%>`, ids 100 and 101 -- which
    would silently drop both translations at load time. This is also what the
    plugin writes: `TextHelper.EscapeNewlines` escapes `//`, `\\`, `=`, LF and CR.
    The `'='` pass runs LAST, after the backslash-doubling pass, so that a literal
    backslash the original text placed in front of an `'='` is already `\\\\` by
    then and cannot be mistaken for the start of this escape.
    """
    text = text.replace("\r\n", "\n").replace("\\", "\\\\")
    text = text.replace("\n", "\\n").replace("\r", "\\r")
    return text.replace("=", "\\=")


def normalize_en(text: str) -> str:
    """Fold the three line-break spellings and clean full-width punctuation."""
    text = PLACEHOLDER_RE.sub("\n", text)
    text = text.translate(PUNCT_MAP)
    text = LEADING_BULLET_RE.sub("", text)
    return text


def load_inventory(inv: Path) -> list[dict]:
    return json.loads(inv.read_text(encoding="utf-8"))


def load_parts(base: Path, patterns: list[str]) -> dict[int, str]:
    out: dict[int, str] = {}
    overrides: dict[int, list[tuple[str, str, str]]] = {}
    for pattern in patterns:
        for path in sorted(base.glob(pattern)):
            for lineno, line in enumerate(
                path.read_text(encoding="utf-8").splitlines(), 1
            ):
                if not line.strip():
                    continue
                if "\t" not in line:
                    print(
                        f"AVISO: {path.name}:{lineno} sem TAB, ignorado: {line!r}",
                        file=sys.stderr,
                    )
                    continue
                raw_id, _, en = line.partition("\t")
                try:
                    idx = int(raw_id)
                except ValueError:
                    print(
                        f"AVISO: {path.name}:{lineno} id invalido: {raw_id!r}",
                        file=sys.stderr,
                    )
                    continue
                if idx in out and out[idx] != en:
                    # Later parts are patch layers over earlier ones (part3 fixes
                    # the line breaks of entries already present in part1/part2).
                    overrides.setdefault(idx, []).append((path.name, out[idx], en))
                out[idx] = en
    if overrides:
        print(
            f"INFO: {len(overrides)} ids sobrescritos por um patch posterior "
            f"(ultima camada vence)"
        )
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("base", type=Path, help="Diretorio com todo.json e en_part*.tsv")
    ap.add_argument("--parts", nargs="*", default=["en_part*.tsv"])
    args = ap.parse_args(argv)

    base: Path = args.base
    inv = load_inventory(base / "todo.json")
    parts = load_parts(base, args.parts)

    problems: list[str] = []
    rows: list[dict] = []
    mapping: dict[str, str] = {}
    for item in inv:
        idx = item["i"]
        jp = item["jp"]
        en = parts.get(idx, "")
        if not en:
            problems.append(f"id {idx} sem traducao: {jp!r}")
            status = "missing"
        else:
            en = normalize_en(en)
            if en == jp:
                problems.append(f"id {idx} traduzido identico ao original")
                status = "untranslated"
            elif en.count("\n") != jp.count("\n"):
                problems.append(
                    f"id {idx} quebras divergentes: jp={jp.count(chr(10))} en={en.count(chr(10))}"
                )
                status = "layout_mismatch"
            else:
                status = "ok"
        if en:
            if jp in mapping and mapping[jp] != en:
                problems.append(f"id {idx} colide com traducao anterior de mesmo JP")
            mapping[jp] = en
        rows.append(
            {
                "id": idx,
                "status": status,
                "role": item["role"],
                "tier": item["tier"],
                "jp": jp,
                "en": en,
                "jp_newlines": jp.count("\n"),
                "en_newlines": en.count("\n") if en else 0,
            }
        )

    (base / "translation_map.json").write_text(
        json.dumps(mapping, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    # XUnity's manual_translations.txt is line oriented: one `original=translated`
    # record per line, and the loader (`TextHelper.ReadTranslationLineAndDecode`)
    # throws a whole record away as soon as it sees a second unescaped '='. Source
    # strings can carry one inside TMP rich text -- <size=130%>, ids 100 and 101 --
    # so `escape_xunity` now writes '\=' for it. The count below is therefore an
    # INFO (how many records needed the escape), not a warning: nothing is
    # ambiguous in the generated file any more. `verify_unity_translations.py`
    # re-parses the file with a faithful port of the plugin's reader as the gate.
    escaped_eq = [jp for jp in mapping if "=" in jp]
    (base / "manual_translations.txt").write_text(
        "".join(f"{escape_xunity(jp)}={escape_xunity(en)}\n" for jp, en in mapping.items()),
        encoding="utf-8",
    )
    if escaped_eq:
        print(
            f"INFO: {len(escaped_eq)} textos contem '=' interno (rich text TMP como "
            f"<size=130%>); gravados como '\\=' para o leitor do XUnity "
            f"nao descartar a linha.",
        )
        for jp in escaped_eq:
            print(f"  contem '=': {jp[:60]!r}")
    with (base / "translation_report.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        for r in rows:
            d = dict(r)
            d["jp"] = d["jp"].replace("\n", "\\n")
            d["en"] = d["en"].replace("\n", "\\n")
            w.writerow(d)

    ok = sum(1 for r in rows if r["status"] == "ok")
    print(f"Total: {len(rows)} | traduzidos: {ok} | pendentes: {len(rows) - ok}")
    print(f"Pares jp->en: {len(mapping)}")
    print(f"Saida em: {base.resolve()}")
    for p in problems[:20]:
        print(f"  {p}", file=sys.stderr)
    if len(problems) > 20:
        print(f"  ... e mais {len(problems) - 20}", file=sys.stderr)
    return 0 if ok == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
