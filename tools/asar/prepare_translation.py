"""Gera a fila de textos únicos para traducao, preservando tags como marcadores."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pendentes", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    first_index: dict[str, int] = {}
    entries: list[dict[str, object]] = []
    with args.pendentes.open(encoding="utf-8") as fh:
        for line in fh:
            row = json.loads(line)
            key = row["com_placeholders"]
            if key in first_index:
                entries[first_index[key]]["ocorrencias"] += 1  # type: ignore[index]
                continue
            first_index[key] = len(entries)
            entries.append(
                {
                    "id": len(entries),
                    "texto": key,
                    "texto_base": row["texto_base"],
                    "ocorrencias": 1,
                    "caminho": row["caminho"],
                    "linha": row["linha"],
                }
            )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="\n") as fh:
        for entry in entries:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    print(f"entradas={len(entries)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
