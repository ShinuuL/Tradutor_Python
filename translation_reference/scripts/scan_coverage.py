# -*- coding: utf-8 -*-
"""Mede a cobertura de traducao de um scan contra o estado real do jogo.

Responde "quanto ainda esta em japones" sem confiar no relatório de traducao.
Cada item do scan e resolvido no arquivo do jogo e comparado com o texto que o
scan registrou:

- ``translated``  o valor atual difere do scan (ja foi traduzido/alterado)
- ``pending``     o valor atual e identico ao scan (continua sem traducao)
- ``unresolved``  o caminho nao resolve no arquivo atual (caminho morto)
- ``absent``      o arquivo do item nao existe mais no jogo

A resolucao usa EXATAMENTE ``appliers.parse_source_key`` + ``appliers._walk``,
que e o mesmo caminho usado na escrita. Medir com uma reimplementacao propria
e o que produz numeros falsos: a primeira versao desta ferramenta carregava so
``CommonEvents.json`` e reportava 15.425 itens como irresolviveis quando o
scan cobre 231 arquivos.

Somente leitura: nada e escrito no jogo. As saidas vao para ``--out-dir``.

Uso:
    py -3 scan_coverage.py --scan reports/mcp_scan/Jogo/scan.jsonl \
        --game-root "D:\\Segredo\\Jogo" --out-dir reports/coverage/Jogo
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))

from appliers import parse_source_key, _walk  # noqa: E402  (canonical resolver)

STATUS_ORDER = ("translated", "pending", "unresolved", "absent")
CJK_RANGES = (
    (0x3040, 0x30FF),   # hiragana + katakana
    (0x4E00, 0x9FFF),   # CJK ideographs
)


def _read_json(path, encoding):
    raw = path.read_bytes()
    for candidate in (encoding, "utf-8-sig", "utf-8"):
        if not candidate:
            continue
        try:
            return json.loads(raw.decode(candidate))
        except (UnicodeDecodeError, ValueError):
            continue
    raise ValueError("nao foi possivel decodificar como JSON")


def _read_text_lines(path, encoding):
    raw = path.read_bytes()
    for candidate in (encoding, "utf-8-sig", "utf-8", "cp932", "shift_jis"):
        if not candidate:
            continue
        try:
            return raw.decode(candidate).splitlines()
        except (UnicodeDecodeError, LookupError):
            continue
    raise ValueError("nao foi possivel decodificar como texto")


def _has_cjk(value):
    return any(
        lo <= ord(ch) <= hi
        for ch in str(value)
        for lo, hi in CJK_RANGES
    )


def _normalize(value):
    return str(value).strip() if value is not None else ""


def _load_scan(scan_path):
    records = []
    with scan_path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except ValueError:
                continue
    return records


def _classify_json(record, data):
    """Compara o valor apontado por ``source_key`` com o texto do scan.

    ``data`` e o JSON ja carregado pelo chamador: reprocessar um arquivo de
    dezenas de MB para cada um dos milhares de itens que apontam para ele
    torna a medicao inviavel.
    """
    try:
        tokens = parse_source_key(record["source_key"])
    except ValueError as exc:
        return "unresolved", "", "source_key invalido: %s" % exc
    try:
        current = _walk(data, tokens)
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        return "unresolved", "", "caminho nao resolve: %r" % (exc,)
    return ("translated" if _normalize(current) != _normalize(record.get("text"))
            else "pending"), _normalize(current), ""


def _classify_text(record, lines):
    """Sem ``source_key``: o item e enderecado por numero de linha."""
    index = int(record.get("line") or 0) - 1
    if index < 0 or index >= len(lines):
        return "unresolved", "", "linha %s fora do arquivo" % record.get("line")
    current = lines[index]
    return ("translated" if _normalize(current) != _normalize(record.get("text"))
            else "pending"), _normalize(current), ""


def measure(scan_path, game_root):
    """Mede item a item, abrindo cada arquivo uma unica vez.

    Os registros sao agrupados por arquivo para que cada JSON grande seja
    lido e decodificado uma so vez, e descartado antes do proximo arquivo:
    manter os 231 arquivos em memoria ao mesmo tempo nao e necessario nem
    barato.
    """
    records = _load_scan(scan_path)
    by_file = defaultdict(list)
    for record in records:
        by_file[str(record.get("file") or "")].append(record)

    rows = []
    for rel in sorted(by_file):
        batch = by_file[rel]
        path = game_root / rel
        if not path.is_file():
            for record in batch:
                rows.append(
                    _row(record, "absent", "", "arquivo ausente no jogo")
                )
            continue
        encoding = batch[0].get("encoding")
        payload = None
        load_error = ""
        is_json = any(record.get("source_key") for record in batch)
        try:
            payload = (
                _read_json(path, encoding)
                if is_json
                else _read_text_lines(path, encoding)
            )
        except (OSError, ValueError) as exc:
            load_error = "arquivo ilegivel: %s" % exc
        for record in batch:
            if load_error:
                status, current, reason = "unresolved", "", load_error
            elif record.get("source_key"):
                status, current, reason = _classify_json(record, payload)
            else:
                status, current, reason = _classify_text(record, payload)
            rows.append(_row(record, status, current, reason))
        del payload
    return rows


def _row(record, status, current, reason):
    return {
        "item_id": record.get("item_id", ""),
        "file": record.get("file", ""),
        "source_key": record.get("source_key", ""),
        "line": record.get("line", 0),
        "extension": record.get("extension", ""),
        "reason": record.get("reason", ""),
        "status": status,
        "detail": reason,
        "scan_text": record.get("text", ""),
        "current_text": current,
        "current_has_cjk": _has_cjk(current),
    }


def write_outputs(rows, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    jsonl = out_dir / "coverage.jsonl"
    with jsonl.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    counts = {status: 0 for status in STATUS_ORDER}
    per_file = defaultdict(lambda: defaultdict(int))
    for row in rows:
        counts[row["status"]] += 1
        per_file[row["file"]][row["status"]] += 1

    total = len(rows)
    resolved = total - counts["unresolved"] - counts["absent"]
    coverage = (100.0 * counts["translated"] / resolved) if resolved else 0.0

    lines = [
        "# Cobertura de traducao",
        "",
        "Medido contra o estado real do jogo, resolvendo cada item do scan.",
        "",
        "## Resumo",
        "",
        "- Itens no scan: **%d**" % total,
        "- Traduzidos: **%d**" % counts["translated"],
        "- Pendentes: **%d**" % counts["pending"],
        "- Nao resolvidos: **%d**" % counts["unresolved"],
        "- Arquivo ausente: **%d**" % counts["absent"],
        "- Cobertura: **%.1f%%** (%d de %d itens resolvivel)" % (
            coverage, counts["translated"], resolved),
        "",
        "## Pendentes por arquivo (top 25)",
        "",
        "| arquivo | pendentes | traduzidos | nao resolvidos |",
        "|---|---:|---:|---:|",
    ]
    ranked = sorted(
        ((rel, c) for rel, c in per_file.items() if c["pending"]),
        key=lambda item: (-item[1]["pending"], item[0]),
    )
    for rel, c in ranked[:25]:
        lines.append(
            "| %s | %d | %d | %d |"
            % (rel, c["pending"], c["translated"], c["unresolved"])
        )
    if not ranked:
        lines.append("| (nenhum) | 0 | 0 | 0 |")

    problems = [r for r in rows if r["status"] in ("unresolved", "absent")]
    lines += [
        "",
        "## Pendencias de resolucao (%d)" % len(problems),
        "",
    ]
    if problems:
        lines += ["| item | arquivo | detalhe |", "|---|---|---|"]
        for row in problems[:40]:
            lines.append(
                "| %s | %s | %s |"
                % (row["item_id"], row["file"], row["detail"])
            )
        if len(problems) > 40:
            lines.append("")
            lines.append("_... e mais %d em `coverage.jsonl`._" % (len(problems) - 40))
    else:
        lines.append("Nenhuma: todo item do scan resolveu no jogo.")

    summary = out_dir / "coverage.summary.md"
    summary.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return counts, coverage, total, resolved, jsonl, summary


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Mede a cobertura de traducao de um scan contra o jogo."
    )
    parser.add_argument("--scan", required=True)
    parser.add_argument("--game-root", required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args(argv)

    scan_path = Path(args.scan)
    game_root = Path(args.game_root)
    if not scan_path.is_file():
        print("ERRO: scan nao encontrado: %s" % scan_path)
        return 2
    if not game_root.is_dir():
        print("ERRO: raiz do jogo nao encontrada: %s" % game_root)
        return 2

    rows = measure(scan_path, game_root)
    counts, coverage, total, resolved, jsonl, summary = write_outputs(
        rows, Path(args.out_dir)
    )

    print("Itens no scan   : %d" % total)
    for status in STATUS_ORDER:
        print("  %-12s: %d" % (status, counts[status]))
    print("Cobertura       : %.1f%% (%d de %d resolviveis)" % (coverage, counts["translated"], resolved))
    print("Relatorio JSONL : %s" % jsonl)
    print("Resumo MD       : %s" % summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
