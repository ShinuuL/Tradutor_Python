#!/usr/bin/env python3
"""Read-only extractor of localized strings from Unity SerializedFile `.assets`.

Unity serializes every `string` field as: 4-byte alignment padding, then an
int32 (little-endian) *byte* length, then the raw UTF-8 bytes. The alignment
happens **before** the length field, not after the payload, so the invariant we
can rely on is `offset_of_length_field % 4 == 0` -- not the end of the string.

This walks the data region 4 bytes at a time and decodes every field that
satisfies that invariant. It never writes to the game directory.

Usage:
    python translation_reference/scripts/extract_unity_assets_strings.py <game_root> \
        --out-dir reports/unity_assets/<jogo>
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import struct
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

# Unity SerializedFile metadata always starts with this ASCII build stamp.
UNITY_VERSION_RE = re.compile(rb"^\d{4}\.\d+\.\d+[abfp]\d+")
MIN_STR = 1
MAX_STR = 16384

# Hiragana, Katakana, CJK ideographs, halfwidth katakana.
CJK_RE = re.compile(r"[\u3040-\u309f\u30a0-\u30ff\u4e00-\u9fff\uff66-\uff9d]")

# Sentence punctuation that only ever shows up in prose the player reads.
# Deliberately excludes (), [], quotes, colon and tilde: those are common in
# developer-facing names such as "slice \u30a6\u30a3\u30f3\u30c9\u30a6 (3)".
PROSE_PUNCT = "。！？!?…‥♥♡"

# Tokens that mark an internal identifier even when a JP word is glued on.
INTERNAL_TOKENS = re.compile(
    r"(?:^|[\s_\-])(?:TMP|Text|Canvas|Button|Sprite|Image|Handle|Background|"
    r"Node|Group|Object|Prefab|Collider|RectTransform|Animator|Event|Panel|"
    r"Script|Data|List|Manager|Controller|System|Scene|Icon|Label|Field|"
    r"Talk|Player|Ver|OnClick|Random|Status|Point|Display|Trigger|Window|"
    r"Slice|End|Option|Gauge|Set|Item|Audio|BGM|SE|Voice|Anim|Material|Shader|"
    r"Plane|Mesh|Quad|Room|Door|Stairs|Hall|Launcher|Layout|Header|Footer|"
    r"Save|Load|Config|Sys|Speed|Hue|Wheel|Rotate|Copy|Setup|Content|Graphic)\b"
)

IDENT_CHARS_RE = re.compile(r"^[\w\s\u3040-\u30ff\u4e00-\u9fff\-_()\[\]]+$", re.UNICODE)

# A string that opens with an ASCII identifier token is a GameObject / asset name,
# e.g. "TalkEv_S3_01B_OPPAI" or "Text (TMP) \u3042\u3064\u307e". The token is separated
# from the JP label by "_" or whitespace, or glued straight onto it
# ("ButtonUL4\u597d\u304d\u306a\u4eba\u3044\u308b\uff1f" has no separator at all).
#
# The glue case is restricted to kana/kanji on purpose. A fullwidth digit or
# fullwidth punctuation after the token means the rest is a Japanese sentence,
# not a name: "Scene\uff10\u3078\u79fb\u52d5\u3057\u307e\u3059\u304b\uff1f" is a UI prompt,
# whereas the GameObject would be spelled "Scene0" in ASCII.
LEADING_IDENT_RE = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9_+.&/\\-]*[A-Za-z0-9)(]"
    r"(?=[_\s\u3040-\u309f\u30a0-\u30ff\u4e00-\u9fff])"
)

# Scene blobs hold GameObject names; shared assets hold the actual script data.
SCENE_PREFIXES = ("level", "globalgamemanagers")

# Files worth opening: Unity SerializedFile blobs (assets bundles and levels).
SERIALIZED_SUFFIXES = (".assets", ".resS", ".resource", ".resource.ress")
SERIALIZED_EXACT = ("level", "globalgamemanagers", "globalgamemanagers.assets")
SERIALIZED_PREFIXES = ("level", "sharedassets", "globalgamemanagers", "resources.assets")


@dataclass(frozen=True)
class Row:
    file: str
    offset: int
    byte_len: int
    char_len: int
    lang: str  # "jp" | "ascii" | "other"
    tier: str  # "scene" | "data"
    role: str  # "dialogue" | "ui" | "internal_name" | "other"
    reason: str
    text: str


def is_serialized_file(path: Path) -> bool:
    name = path.name.lower()
    if path.suffix.lower() in SERIALIZED_SUFFIXES:
        return True
    if any(name.startswith(p) for p in SERIALIZED_PREFIXES):
        return True
    return name in SERIALIZED_EXACT


def has_unity_stamp(path: Path) -> bool:
    """A real SerializedFile begins with an NUL-padded header then `6000.3.3f1`."""
    try:
        with path.open("rb") as fh:
            head = fh.read(0x80)
    except OSError:
        return False
    return any(UNITY_VERSION_RE.match(head[off : off + 16]) for off in (0x20, 0x30, 0x40))


def decode_string_at(buf: bytes, off: int) -> str | None:
    """Decode a length-prefixed UTF-8 string whose length field sits at `off`."""
    if off % 4 != 0:
        return None
    (blen,) = struct.unpack_from("<i", buf, off)
    if not (MIN_STR <= blen <= MAX_STR) or off + 4 + blen > len(buf):
        return None
    raw = buf[off + 4 : off + 4 + blen]
    if b"\x00" in raw:
        return None
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if not text or not all(c.isprintable() or c in "\n\t" for c in text):
        return None
    return text


def classify(text: str, tier: str) -> tuple[str, str, str]:
    """Return (lang, role, reason).

    Without a type tree we cannot tell a GameObject's `m_Name` from a text
    component's `m_text`, so the classifier is deliberately biased towards
    *over*-inclusion: a false positive costs one extra row in the report, a
    false negative drops a line the player must read.
    """
    if all(ord(c) < 128 for c in text):
        return "ascii", "internal_name", "ascii identifier (no translation)"
    if not CJK_RE.search(text):
        return "other", "other", "non-ascii, non-japanese script"

    punct = sum(1 for c in text if c in PROSE_PUNCT)
    has_nl = "\n" in text

    # A leading ASCII identifier token means this is a GameObject / asset name.
    # Checked before the prose rules on purpose: scene blobs are full of strings
    # like "2-2_ButtonUR2 \u8db3\u3059\u3079\u3059\u3079\u3060\u306d\uff5e" that end in a
    # full-width tilde but are never shown to the player.
    if LEADING_IDENT_RE.match(text):
        return "jp", "internal_name", "ascii identifier token + jp label"
    if INTERNAL_TOKENS.search(text):
        return "jp", "internal_name", "internal Unity object token"

    if has_nl or punct >= 1:
        return "jp", "dialogue", "line break or sentence punctuation"
    if len(text) <= 20 and IDENT_CHARS_RE.match(text) and tier == "scene":
        return "jp", "internal_name", "short scene label (gamobject name)"
    if len(text) <= 20 and IDENT_CHARS_RE.match(text):
        return "jp", "ui", "short standalone label"
    return "jp", "dialogue", "japanese, no identifier signal"


def scan_file(path: Path, root: Path) -> list[Row]:
    data = path.read_bytes()
    rel = path.relative_to(root).as_posix()
    tier = "scene" if any(path.name.lower().startswith(p) for p in SCENE_PREFIXES) else "data"
    rows: list[Row] = []
    for off in range(0, len(data) - 4, 4):
        text = decode_string_at(data, off)
        if text is None:
            continue
        lang, role, reason = classify(text, tier)
        if role == "other" and lang == "other":
            continue
        rows.append(
            Row(
                file=rel,
                offset=off,
                byte_len=len(text.encode("utf-8")),
                char_len=len(text),
                lang=lang,
                tier=tier,
                role=role,
                reason=reason,
                text=text,
            )
        )
    return rows


def dedupe(rows: list[Row]) -> list[Row]:
    seen: set[tuple[str, str, int]] = set()
    out: list[Row] = []
    for r in rows:
        key = (r.file, r.text, r.offset)
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out


def write_csv(path: Path, rows: list[Row]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(Row.__dataclass_fields__))
        w.writeheader()
        for r in rows:
            d = asdict(r)
            d["text"] = d["text"].replace("\n", "\\n")
            w.writerow(d)


def write_jsonl(path: Path, rows: list[Row]) -> None:
    with path.open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(asdict(r), ensure_ascii=False) + "\n")


def write_summary(path: Path, rows: list[Row], scanned: list[str], skipped: list[str]) -> None:
    by_file: dict[str, Counter] = {}
    for r in rows:
        c = by_file.setdefault(r.file, Counter())
        c[f"{r.lang}/{r.role}"] += 1
    dialogue = [r for r in rows if r.role == "dialogue"]
    translatable = {r.text for r in rows if r.role in ("dialogue", "ui")}
    lines = [
        "# Unity assets string inventory (read-only)",
        "",
        "Gerado por `translation_reference/scripts/extract_unity_assets_strings.py`.",
        "Nenhum arquivo do jogo foi modificado.",
        "",
        "## Arquivos varridos",
        "",
    ]
    for f in scanned:
        c = by_file.get(f, Counter())
        detail = ", ".join(f"{k}={v}" for k, v in sorted(c.items())) or "sem strings"
        lines.append(f"- `{f}` -> {detail}")
    if skipped:
        lines += ["", "## Arquivos ignorados", ""] + [f"- `{f}`" for f in skipped]
    lines += [
        "",
        "## Totais",
        "",
        f"- Strings unicas extraidas: **{len({r.text for r in rows})}**",
        f"- Instancias (com offset): {len(rows)}",
        f"- Instancias `jp/dialogue`: **{len(dialogue)}**",
        f"- Textos unicos a traduzir (`dialogue` + `ui`): **{len(translatable)}**",
        f"- Caracteres a traduzir: {sum(len(t) for t in translatable)}",
        "",
        "## Limites da deteccao",
        "",
        "Sem type tree nao e possivel distinguir `m_Name` de `m_text`, entao a",
        "classificacao e heuristica e sesgada para sob-inclusao. Todas as linhas",
        "sao reproduziveis por `file` + `offset` + `byte_len`.",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("game_root", type=Path)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--min-file-size", type=int, default=4096)
    args = ap.parse_args(argv)

    root: Path = args.game_root.resolve()
    if not root.is_dir():
        print(f"ERRO: pasta do jogo nao encontrada: {root}", file=sys.stderr)
        return 2

    candidates = [
        p
        for p in sorted(root.rglob("*"))
        if p.is_file()
        and p.stat().st_size >= args.min_file_size
        and is_serialized_file(p)
    ]

    all_rows: list[Row] = []
    scanned: list[str] = []
    skipped: list[str] = []
    for p in candidates:
        if not has_unity_stamp(p):
            skipped.append(p.relative_to(root).as_posix())
            continue
        rows = dedupe(scan_file(p, root))
        all_rows.extend(rows)
        scanned.append(p.relative_to(root).as_posix())
        print(f"  {p.relative_to(root).as_posix()}: {len(rows)} strings")

    all_rows = dedupe(all_rows)
    out = args.out_dir
    out.mkdir(parents=True, exist_ok=True)
    write_csv(out / "unity_strings.csv", all_rows)
    write_jsonl(out / "unity_strings.jsonl", all_rows)
    write_summary(out / "summary.md", all_rows, scanned, skipped)

    translatable = {r.text for r in all_rows if r.role in ("dialogue", "ui")}
    print(f"\nArquivos varridos: {len(scanned)} (ignorados {len(skipped)})")
    print(f"Instancias: {len(all_rows)}")
    print(f"Textos unicos a traduzir (dialogue+ui): {len(translatable)}")
    print(f"Saida em: {out.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
