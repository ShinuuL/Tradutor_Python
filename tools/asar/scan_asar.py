"""Varredura somente leitura de um app.asar (jogos Tyrano Builder/Electron).

Nao abre o jogo para escrita. Extrai apenas arquivos de texto para dentro do
repositorio e gera relatorio auditável em CSV, JSONL e Markdown.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from asar_io import iter_entries, read_entry, read_header

TEXT_SUFFIXES = {".ks", ".json", ".js", ".txt", ".html", ".css", ".md", ".yml"}
ENCODINGS = ("utf-8-sig", "utf-8", "cp932", "utf-16")

RANGES = {
    "hiragana": re.compile(r"[\u3040-\u309f]"),
    "katakana": re.compile(r"[\u30a0-\u30ff]"),
    "kanji": re.compile(r"[\u4e00-\u9fff]"),
    "katakana_meia_largura": re.compile(r"[\uff66-\uff9f]"),
}
TAG = re.compile(r"\[[^\]]+\]")
VAR = re.compile(r"(?:&|%)\s*[A-Za-z_][A-Za-z0-9_.]*")


def decode_text(raw: bytes) -> tuple[str, str]:
    """Tenta codificações comuns e devolve (texto, nome da codificação)."""
    for name in ENCODINGS:
        try:
            return raw.decode(name), name
        except (UnicodeDecodeError, UnicodeError):
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8/replace"


def classify(line: str) -> str:
    """Separa diálogo traduzível de labels, código e comandos.

    Nomes de variáveis e labels em japonês sao identificadores: traduzi-los
    quebraria o jogo. Por isso nunca entram na lista de tradução.
    """
    stripped = line.strip()
    if stripped.startswith(";"):
        return "comentario"
    if stripped.startswith(("*", "#")):
        return "label"
    if stripped.startswith("@") or re.match(r"^(if|else|for|while)\b", stripped):
        return "comando"
    if re.search(r"[={}$()]", stripped) or TAG.fullmatch(stripped):
        return "codigo"
    return "texto"


def reasons_for(line: str) -> list[str]:
    return [name for name, pattern in RANGES.items() if pattern.search(line)]


def short(text: str, limit: int = 500) -> str:
    return text if len(text) <= limit else text[:limit] + "…"


def mask_placeholders(line: str) -> tuple[str, dict[str, str]]:
    """Troca tags e variáveis por marcadores estáveis para a tradução."""
    found: dict[str, str] = {}

    def add(value: str, letter: str) -> str:
        key = "{{" + letter + str(len(found)) + "}}"
        found[key] = value
        return key

    def tag_repl(match: re.Match[str]) -> str:
        return add(match.group(0), "T")

    masked = TAG.sub(tag_repl, line)
    return VAR.sub(lambda m: add(m.group(0), "V"), masked), found


def run(asar_path: Path, out_dir: Path) -> int:
    header, base = read_header(asar_path)
    extracted = out_dir / "extracted"
    extracted.mkdir(parents=True, exist_ok=True)

    inventory_rows: list[dict[str, Any]] = []
    scan_rows: list[dict[str, Any]] = []
    pending_rows: list[dict[str, Any]] = []
    replacements: dict[str, bytes] = {}

    with asar_path.open("rb") as fh:
        for path, entry in iter_entries(header):
            suffix = Path(path).suffix.lower()
            selected = suffix in TEXT_SUFFIXES
            encoding = ""
            lines_total = 0
            lines_jp = 0
            if selected:
                raw = read_entry(fh, base, entry)
                text, encoding = decode_text(raw)
                # Texto normalizado em UTF-8 para a etapa de traducao.
                rel = path.lstrip("/")
                dest = extracted / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(text, encoding="utf-8", newline="")
                replacements[path] = dest.read_bytes()
                lines_total = len(text.splitlines())
                for number, line in enumerate(text.splitlines(), start=1):
                    reasons = reasons_for(line)
                    if not reasons:
                        continue
                    lines_jp += 1
                    context = classify(line)
                    scan_rows.append(
                        {
                            "caminho": path,
                            "linha": number,
                            "extensao": suffix,
                            "motivo": "+".join(reasons),
                            "contexto": context,
                            "trecho": short(line),
                            "texto_base": short(TAG.sub("", line).strip()),
                            "tags": " | ".join(TAG.findall(line)),
                            "variaveis": " | ".join(VAR.findall(line)),
                            "encoding": encoding,
                        }
                    )
                    if context == "texto":
                        masked, placeholders = mask_placeholders(line)
                        pending_rows.append(
                            {
                                "id": f"{path}:{number}",
                                "caminho": path,
                                "linha": number,
                                "original": line,
                                "texto_base": TAG.sub("", line).strip(),
                                "com_placeholders": masked,
                                "placeholders": placeholders,
                            }
                        )
            inventory_rows.append(
                {
                    "caminho": path,
                    "extensao": suffix,
                    "bytes": int(entry["size"]),
                    "offset": entry["offset"],
                    "encoding": encoding,
                    "selecionado": "sim" if selected else "nao",
                    "linhas": lines_total,
                    "linhas_jp": lines_jp,
                }
            )

    fields = ["caminho", "linha", "extensao", "motivo", "contexto", "trecho", "texto_base", "tags", "variaveis", "encoding"]
    with (out_dir / "scan.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(scan_rows)
    with (out_dir / "scan.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
        for row in scan_rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    with (out_dir / "pendentes.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
        for row in pending_rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    grouped: dict[str, list[str]] = {}
    for row in pending_rows:
        grouped.setdefault(row["texto_base"], []).append(row["id"])
    with (out_dir / "unicos.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
        for text, ids in sorted(grouped.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            fh.write(
                json.dumps(
                    {"texto_base": text, "ocorrencias": len(ids), "ids": ids[:20]},
                    ensure_ascii=False,
                )
                + "\n"
            )

    inv_fields = ["caminho", "extensao", "bytes", "offset", "encoding", "selecionado", "linhas", "linhas_jp"]
    with (out_dir / "inventario.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=inv_fields)
        writer.writeheader()
        writer.writerows(inventory_rows)

    by_ext = Counter(row["extensao"] for row in scan_rows)
    by_reason = Counter(reason for row in scan_rows for reason in row["motivo"].split("+"))
    by_context = Counter(row["contexto"] for row in scan_rows)
    top = sorted((r for r in inventory_rows if r["linhas_jp"]), key=lambda r: -r["linhas_jp"])[:15]
    alvo = sum(r["linhas_jp"] for r in inventory_rows if r["caminho"].startswith("/data/"))
    total = len(scan_rows)

    summary = [
        "# Varredura RJ01675235 (somente leitura)",
        "",
        f"- Origem: `{asar_path}`",
        f"- Arquivos no asar: {len(inventory_rows)}",
        f"- Arquivos de texto extraídos: {sum(r['selecionado'] == 'sim' for r in inventory_rows)}",
        f"- Linhas com japonês: {total}",
        f"- Linhas com japonês em `/data/` (conteúdo do jogo): {alvo}",
        f"- Linhas em engine/dependências: {total - alvo}",
        f"- Linhas de diálogo traduzíveis: {len(pending_rows)}",
        f"- Textos únicos (alvo da tradução): {len(grouped)}",
        "",
        "Identificadores (labels, variáveis, código e comandos) não entram na tradução:",
        "traduzi-los quebraria o jogo.",
        "",
        "## Por extensão",
        "",
    ]
    summary += [f"- `{ext or '(sem extensão)'}`: {count}" for ext, count in by_ext.most_common()]
    summary += ["", "## Por motivo", ""]
    summary += [f"- {reason}: {count}" for reason, count in by_reason.most_common()]
    summary += ["", "## Por contexto", ""]
    summary += [f"- {context}: {count}" for context, count in by_context.most_common()]
    summary += ["", "## Arquivos com mais linhas", ""]
    summary += [f"- `{row['caminho']}`: {row['linhas_jp']}" for row in top]
    summary += [
        "",
        "## Como usar",
        "",
        "- `scan.csv` / `scan.jsonl`: uma linha por string detectada.",
        "- `pendentes.jsonl`: só diálogo, com tags e variáveis mascaradas.",
        "- `unicos.jsonl`: textos únicos ordenados por ocorrência — base do mapa de tradução.",
        "- `inventario.csv`: cobertura completa do asar, inclusive arquivos ignorados.",
        "- `extracted/`: cópia somente dos arquivos de texto, normalizada em UTF-8.",
        "- Nenhum arquivo do jogo foi alterado nesta etapa.",
        "",
    ]
    (out_dir / "resumo.md").write_text("\n".join(summary), encoding="utf-8")

    print(
        f"arquivos={len(inventory_rows)} texto={len(replacements)} linhas_jp={total} "
        f"alvo_data={alvo} dialogo={len(pending_rows)} unicos={len(grouped)}"
    )
    print(f"classes={dict(by_context)}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asar", required=True, type=Path, help="caminho do app.asar (somente leitura)")
    parser.add_argument("--out", required=True, type=Path, help="pasta de saida dentro do repositorio")
    args = parser.parse_args()
    if not args.asar.is_file():
        print(f"asar nao encontrado: {args.asar}", file=sys.stderr)
        return 2
    return run(args.asar, args.out)


if __name__ == "__main__":
    raise SystemExit(main())
