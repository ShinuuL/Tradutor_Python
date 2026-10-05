#!/usr/bin/env python3
"""Verify a hand-written EN translation table against its source inventory.

Checks that matter for a Unity TMP patch, in order of severity:

1. coverage      - every source string has a translation
2. placeholders  - TMP rich-text tags and `{0}`-style slots survive the swap
3. layout        - line-break count and leading blank lines are preserved
4. hygiene       - no Japanese left in the English, no empty or copied-through
                   values, no duplicate keys
5. loader        - `manual_translations.txt` survives the plugin's OWN file
                   reader, and every record decodes back to a key that exists in
                   `translation_map.json` (see `read_translation_line_and_decode`)

Exit code 0 only when nothing at or above `--fail-on` is found.

Usage:
    python translation_reference/scripts/verify_unity_translations.py \
        reports/unity_assets/<jogo> [--fail-on error|warning]
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

TAG_RE = re.compile(r"</?[a-zA-Z][^<>]*>")
SLOT_RE = re.compile(r"\{[0-9a-zA-Z_]+\}")
JAPANESE_RE = re.compile(r"[\u3040-\u309f\u30a0-\u30ff\u4e00-\u9fff\uff66-\uff9d]")
FULLWIDTH_RE = re.compile(r"[\uff01-\uff5e\uff08\uff09\u3001\u3002\u300c\u300d\u300e\u300f]")

LEVELS = ("error", "warning", "info")


def read_translation_line_and_decode(line: str) -> list[str] | None:
    """Faithful port of the XUnity translation-file reader.

    Source: `TextHelper.ReadTranslationLineAndDecode` in
    `XUnity.AutoTranslator.Plugin.Core/Utilities/TextHelper.cs`, repo
    bbepis/XUnity.AutoTranslator (master).

    The plugin loads the whole file first with
    `ReadToEnd().Split(new[]{'\\r','\\n'}, StringSplitOptions.RemoveEmptyEntries)`
    (see `split_like_plugin`), so the `line` given here never contains a real CR
    or LF. The scan below then transcribes the C# char by char; the only
    differences are Python syntax and `string[2]` becoming a two-slot list.
    Returns `[chave, valor]`, or `None` when the plugin throws the record away.
    Raises `ValueError` where the C# throws.
    """
    lines = ["", ""]
    lidx = 0
    escape_next = False
    buf: list[str] = []
    i = 0
    while i < len(line):
        c = line[i]
        if escape_next:
            escape_next = False
            if c == "=":
                buf.append("=")
            elif c == "\\":
                buf.append("\\")
            elif c == "n":
                buf.append("\n")
            elif c == "r":
                buf.append("\r")
            elif c == "u":
                if i + 4 >= len(line):
                    raise ValueError(r"\u sem 4 digitos hex")
                hex4 = line[i + 1 : i + 5]
                try:
                    buf.append(chr(int(hex4, 16)))
                except ValueError:
                    raise ValueError(rf"\u invalido: {hex4!r}") from None
                i += 4
            else:
                # default: the backslash is kept, escaped char is copied too
                buf.append("\\")
                buf.append(c)
        elif c == "\\":
            escape_next = True
        elif c == "=":
            if lidx > 1:
                return None
            lines[lidx] = "".join(buf)
            lidx += 1
            buf = []
        elif c == "%":
            if line[i + 1 : i + 3] == "3D":
                buf.append("=")
                i += 2
            else:
                buf.append("%")
        elif c == "/":
            if line[i + 1 : i + 2] == "/":
                lines[lidx] = "".join(buf)
                lidx += 1
                if lidx == 2:
                    return lines
                return None
            buf.append("/")
        else:
            buf.append(c)
        i += 1
    if lidx != 1:
        return None
    lines[lidx] = "".join(buf)
    return lines


def split_like_plugin(text: str) -> list[str]:
    """`ReadToEnd().Split({'\\r','\\n'}, StringSplitOptions.RemoveEmptyEntries)`."""
    return [part for part in text.replace("\r", "\n").split("\n") if part]


def check(
    inventory: Path, mapping: Path, report: Path, manual: Path
) -> list[tuple[str, str, str]]:
    # The authoritative pairs come from todo.json + translation_map.json. The CSV
    # is only used to cross-check the per-id status column: its fields are
    # newline-escaped for spreadsheet use, so re-reading them would conflate a
    # real line break with a literal two-character "\n" in the source string.
    items = {it["i"]: it["jp"] for it in json.loads(inventory.read_text(encoding="utf-8"))}
    pairs = json.loads(mapping.read_text(encoding="utf-8"))
    status = {
        int(r["id"]): r["status"]
        for r in csv.DictReader(report.open(encoding="utf-8-sig"))
    }
    issues: list[tuple[str, str, str]] = []
    # todo.json keeps every id, translation_map.json collapses duplicate JP, so
    # one JP can own several ids: keep them all and quote the first.
    ids_of: dict[str, list[int]] = {}
    for idx, jp in items.items():
        ids_of.setdefault(jp, []).append(idx)

    # 1. coverage
    for idx, jp in items.items():
        if not pairs.get(jp, "").strip():
            issues.append(("error", "coverage", f"id {idx} sem traducao"))
        if status.get(idx) != "ok":
            issues.append(
                ("error", "coverage", f"id {idx} status={status.get(idx)!r} no relatorio")
            )

    # 2. placeholders (TMP rich text + numeric slots)
    for idx, jp in items.items():
        en = pairs.get(jp, "")
        if not en:
            continue
        for label, pattern in (("tag TMP", TAG_RE), ("slot", SLOT_RE)):
            a, b = Counter(pattern.findall(jp)), Counter(pattern.findall(en))
            if a != b:
                issues.append(
                    (
                        "error",
                        "placeholder",
                        f"id {idx} {label}: jp={dict(a)} en={dict(b)}",
                    )
                )

    # 3. layout
    for idx, jp in items.items():
        en = pairs.get(jp, "")
        if not en:
            continue
        if jp.count("\n") != en.count("\n"):
            issues.append(
                (
                    "warning",
                    "layout",
                    f"id {idx} quebras: jp={jp.count(chr(10))} en={en.count(chr(10))}",
                )
            )
        if len(jp) - len(jp.lstrip("\n")) != len(en) - len(en.lstrip("\n")):
            issues.append(
                ("warning", "layout", f"id {idx} linhas em branco iniciais divergem")
            )

    # 4. hygiene
    for jp, en in pairs.items():
        if not en.strip():
            issues.append(("error", "hygiene", f"traducao vazia para {jp[:40]!r}"))
        if en == jp:
            issues.append(("error", "hygiene", f"traducao igual ao original: {jp[:40]!r}"))
        if JAPANESE_RE.search(en):
            issues.append(
                ("warning", "hygiene", f"kanji/kana no EN: {en[:50]!r} (origem {jp[:30]!r})")
            )
        if FULLWIDTH_RE.search(en):
            issues.append(
                ("warning", "hygiene", f"pontuacao fullwidth no EN: {en[:50]!r}")
            )
        if " <br" in en or "<br>" in en.lower() and "\n" not in en:
            issues.append(("error", "hygiene", f"<br> vazado no EN: {en[:50]!r}"))

    # 5. loader -- replay the plugin's own reader over the file that ships.
    # `merge_unity_translations.py` writes the records in `mapping.items()`
    # order, one per line, so line N must decode to the Nth key of `pairs`; that
    # is what lets a dropped record still be reported against its id.
    records = split_like_plugin(manual.read_text(encoding="utf-8"))
    expected_keys = list(pairs)
    if len(records) != len(expected_keys):
        issues.append(
            (
                "error",
                "loader",
                f"{manual.name}: {len(records)} linhas para {len(expected_keys)} pares",
            )
        )
    parsed = 0
    for lineno, record in enumerate(records, 1):
        if lineno <= len(expected_keys):
            owners = ids_of.get(expected_keys[lineno - 1]) or []
            expect = f"id {owners[0]}" if owners else "id ?"
        else:
            expect = f"linha {lineno}"
        try:
            pair = read_translation_line_and_decode(record)
        except ValueError as exc:
            issues.append(
                ("error", "loader", f"{expect} {manual.name}:{lineno} leitor lancou: {exc}")
            )
            continue
        if pair is None:
            issues.append(
                (
                    "error",
                    "loader",
                    f"{expect} {manual.name}:{lineno} descartada pelo leitor do XUnity "
                    f"(sem '=' ou com um 2o '='): {record[:70]!r}",
                )
            )
            continue
        parsed += 1
        key, value = pair[0], pair[1]
        if key not in pairs:
            issues.append(
                (
                    "error",
                    "loader",
                    f"{expect} {manual.name}:{lineno} chave fora do translation_map.json: "
                    f"{key[:60]!r}",
                )
            )
        elif pairs[key] != value:
            issues.append(
                (
                    "error",
                    "loader",
                    f"{expect} {manual.name}:{lineno} valor diverge do translation_map.json: "
                    f"{value[:60]!r} != {pairs[key][:60]!r}",
                )
            )
    if not records:
        issues.append(("error", "loader", f"{manual.name}: nenhum registro gerado"))
    else:
        print(
            f"INFO: leitor do XUnity: {parsed}/{len(records)} linhas decodificadas "
            f"em [chave, valor], chaves conferidas contra translation_map.json"
        )
    return issues


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("base", type=Path)
    ap.add_argument("--fail-on", choices=LEVELS, default="error")
    args = ap.parse_args(argv)

    issues = check(
        args.base / "todo.json",
        args.base / "translation_map.json",
        args.base / "translation_report.csv",
        args.base / "manual_translations.txt",
    )
    cutoff = LEVELS.index(args.fail_on)
    for level, kind, msg in issues:
        print(f"[{level.upper():7s}] {kind:12s} {msg}", file=sys.stderr)

    by_kind = Counter((level, kind) for level, kind, _ in issues)
    print("\nResumo:")
    for (level, kind), n in sorted(by_kind.items()):
        print(f"  {level:8s} {kind:12s} {n}")
    if not issues:
        print("  nenhuma pendencia")

    fatal = sum(1 for lvl, _, _ in issues if LEVELS.index(lvl) <= cutoff)
    print(f"\nTotal de issues: {len(issues)} | falha em >= {args.fail_on}: {fatal}")
    return 1 if fatal else 0


if __name__ == "__main__":
    raise SystemExit(main())
