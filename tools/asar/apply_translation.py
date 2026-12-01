"""Aplica o mapa de traducoes e gera um build jogavel sem alterar o original."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

from asar_io import read_header, write_asar

JP = re.compile(r"[\u3040-\u309f\u30a0-\u30ff\u4e00-\u9fff\uff66-\uff9f]")
MARKER = re.compile(r"\{\{[TV]\d+\}\}")


def load_entries(path: Path) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for line in path.open(encoding="utf-8"):
        row = json.loads(line)
        out[row["texto"]] = row
    return out


def load_translations(path: Path) -> dict[int, str]:
    out: dict[int, str] = {}
    for line in path.open(encoding="utf-8"):
        row = json.loads(line)
        out[int(row["id"])] = row["traducao"]
    return out


def restore(line: str, placeholders: dict[str, str]) -> str:
    for marker, value in placeholders.items():
        line = line.replace(marker, value)
    return line


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asar", required=True, type=Path)
    parser.add_argument("--jogo", required=True, type=Path, help="pasta original do jogo (somente leitura)")
    parser.add_argument("--pendentes", required=True, type=Path)
    parser.add_argument("--entradas", required=True, type=Path)
    parser.add_argument("--traducoes", required=True, type=Path)
    parser.add_argument("--reports", required=True, type=Path, help="pasta reports/rj01675235")
    parser.add_argument("--build", required=True, type=Path)
    args = parser.parse_args()

    if args.build.resolve() == args.jogo.resolve() or args.jogo.resolve() in args.build.resolve().parents:
        print("build nao pode ficar dentro da pasta do jogo", file=sys.stderr)
        return 2

    entries = load_entries(args.entradas)
    translations = load_translations(args.traducoes)
    header, _ = read_header(args.asar)

    problems: list[str] = []
    applied = 0
    by_file: dict[str, dict[int, str]] = {}
    with args.pendentes.open(encoding="utf-8") as fh:
        for raw in fh:
            row = json.loads(raw)
            key = row["com_placeholders"]
            entry = entries.get(key)
            if entry is None:
                problems.append(f"entrada ausente: {row['id']}")
                continue
            translated = translations.get(int(entry["id"]))
            if translated is None:
                problems.append(f"traducao ausente: id={entry['id']} {row['id']}")
                continue
            if JP.search(translated.replace(" ", "")):
                problems.append(f"japones residual: id={entry['id']}")
                continue
            expected = sorted(MARKER.findall(key))
            got = sorted(MARKER.findall(translated))
            if expected != got:
                problems.append(f"placeholders divergentes: id={entry['id']} {expected} != {got}")
                continue
            path = row["caminho"]
            final = restore(translated, row["placeholders"])
            by_file.setdefault(path, {})[int(row["linha"])] = final
            applied += 1

    if problems:
        print(f"validacao falhou: {len(problems)} problemas")
        for problem in problems[:20]:
            print(" -", problem)
        return 1

    replacements: dict[str, bytes] = {}
    for path, lines in by_file.items():
        rel = path.lstrip("/")
        # O texto vem da copia extraida pelo scanner, ja normalizada em UTF-8.
        extracted = args.reports / "extracted" / rel
        if not extracted.is_file():
            # Fallback: reconstruir a partir do mapa de linhas originais pendentes.
            problems.append(f"arquivo extraido ausente: {rel}")
            continue
        original = extracted.read_text(encoding="utf-8").splitlines(keepends=True)
        for number, translated in lines.items():
            index = number - 1
            if index >= len(original):
                problems.append(f"linha fora do alcance: {path}:{number}")
                continue
            ending = "\r\n" if original[index].endswith("\r\n") else "\n" if original[index].endswith("\n") else ""
            original[index] = translated + ending
        replacements[path] = "".join(original).encode("utf-8")

    if problems:
        print(f"validacao falhou: {len(problems)} problemas")
        for problem in problems[:20]:
            print(" -", problem)
        return 1

    args.build.mkdir(parents=True, exist_ok=True)
    shutil.copytree(args.jogo, args.build, dirs_exist_ok=True)
    dest = args.build / "resources" / "app.asar"
    size = write_asar(args.asar, dest, replacements, header=header)

    relatorio = args.reports / "aplicacao.md"
    relatorio.write_text(
        "\n".join(
            [
                "# Aplicação da tradução",
                "",
                f"- Origem (inalterada): `{args.asar}`",
                f"- Build: `{dest}` ({size} bytes)",
                f"- Linhas traduzidas: {applied}",
                f"- Arquivos .ks/.json alterados: {len(replacements)}",
                "- Validação: nenhum japonês residual nos textos traduzidos; marcadores preservados.",
                "",
            ]
        ),
        encoding="utf-8",
    )
    print(f"aplicadas={applied} arquivos={len(replacements)} build={size}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
