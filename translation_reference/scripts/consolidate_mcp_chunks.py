# -*- coding: utf-8 -*-
"""Consolida os chunks JSONL do fluxo MCP em copias traduzidas do jogo.

Os workers do fluxo MCP entregam pares ``source -> target`` em JSONL
(``index``, ``item_id``, ``source``, ``target``). O ``apply`` do
``translate_game_text.py``, porem, copia ARQUIVOS inteiros de
``--translated-dir`` sobre a raiz do jogo: ele nao sabe ler pares. Este
script fecha essa ponte.

Reaproveita ``lib/appliers.py::apply_to_copy``, que preserva estrutura JSON,
encoding, BOM e ordem de linhas, e grava o relatorio no mesmo formato do
pipeline (``translation_report.csv`` com os mesmos campos).

Exemplo::

    python consolidate_mcp_chunks.py \
        --scan reports/mcp_scan/Lulumachi/scan.jsonl \
        --chunks-dir reports/translated/Lulumachi/_mcp_chunks \
        --game-root "D:/Segredo/Lulumachi" \
        --out-dir reports/translated/Lulumachi

Nao escreve na raiz do jogo: apenas gera as copias em ``--out-dir``. A
escrita no jogo continua sendo o subcomando ``apply`` sancionado.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

LIB_DIR = Path(__file__).resolve().parent / "lib"
if str(LIB_DIR) not in sys.path:
    sys.path.insert(0, str(LIB_DIR))

import appliers  # noqa: E402

CSV_FIELDS = [
    "item_id",
    "status",
    "file",
    "line",
    "source_key",
    "source",
    "translated",
    "notes",
]
REPORT_CSV = "translation_report.csv"

# Chunks ja consolidados nao entram: sao fonte de verdade das traducoes.
_META_KEY = "record_type"

# Japones que NAO pode sobrar numa traducao aceita. As tags <...> sao markup do
# jogo (nome do orador) e devem ser preservadas literalmente -- por isso ficam
# de fora da deteccao. 【...】 tambem: ali mora nome proprio, e deixar o nome
# em japones e preferivel a inventar uma traducao.
_CJK = re.compile("[\u3040-\u30ff\u4e00-\u9fff]")
_TAGS = re.compile(r"<[^>]*>|\\c\[\d+\]|【[^】]*】")
_WHITESPACE = re.compile(r"[\s\u3000]+")


def _visible(text):
    """Texto sem markup do jogo: sobram as palavras realmente traduziveis."""
    return _TAGS.sub("", str(text or "")).replace("\\n", "")


def looks_untranslated(source, target):
    """Avalia a traducao. Devolve (motivo, fatal) ou (None, False).

    ``fatal`` marca o que nao pode ir para o jogo de jeito nenhum: texto
    vazio, e o caso perigoso de o worker devolver a propria origem -- as vezes
    so poupando um espaco de largura inteira. Como a folha fica diferente da
    original, o aplicador aceitaria isso como traducao valida.

    O que nao e fatal fica so em relatorio: gemido e onomatopeia traduction
    com simbolos ("—————", "~~") legitimamente nao tem letra nenhuma, e
    japones residual costuma ser nome proprio que o jogo mostra entre
    colchetes. Julgar esses casos aqui seria inventar traducao.
    """
    src_vis, tgt_vis = _visible(source), _visible(target)
    if not tgt_vis.strip():
        return "traducao vazia", True
    if _WHITESPACE.sub("", src_vis) == _WHITESPACE.sub("", tgt_vis):
        return "traducao identica a origem (ignorando espacos e markup)", True
    if _CJK.search(tgt_vis):
        return "japones residual fora de tag e de nome proprio", True
    if _CJK.search(src_vis) and not re.search(r"[A-Za-z]", tgt_vis):
        return "traducao sem letra latina (pode ser onomatopeia)", False
    return None, False



def _iter_jsonl(path):
    """Le JSONL tolerante: linha invalida e pulada, nao derruba o lote."""
    with path.open(encoding="utf-8") as handle:
        for raw in handle:
            raw = raw.strip()
            if not raw:
                continue
            try:
                yield json.loads(raw)
            except json.JSONDecodeError:
                continue


def load_scan(scan_path):
    """item_id -> linha do scan (o scan e a unica fonte de file/source_key)."""
    index = {}
    for row in _iter_jsonl(scan_path):
        item_id = str(row.get("item_id") or "")
        if not item_id:
            continue
        index[item_id] = row
    return index


def collect_chunk_files(chunks_dir):
    """Todos os JSONL de traducao: chunk final, pilot e partes em _parts.

    A ordem e determinista e da prioridade aos chunks consolidados: um
    ``chunk_*.jsonl`` tem ``final_ok`` e por isso prevalece sobre a parte
    bruta do mesmo item.
    """
    chunks_dir = Path(chunks_dir)
    finals = sorted(chunks_dir.glob("chunk_*.jsonl"))
    pilots = sorted(chunks_dir.glob("pilot_*.jsonl"))
    parts = sorted((chunks_dir / "_parts").glob("*/part_*.jsonl"))
    return finals + pilots + parts


def collect_translations(chunk_files, scan_index):
    """Agrega item_id -> target. Conflitos e recusas sao registrados, nao escondidos.

    Traducao que nao traduz de verdade e barrada aqui: escrever no jogo uma
    linha que continua em japones e pior do que deixa-la como estava.
    """
    translations = {}
    origin = {}
    conflicts = []
    unknown_ids = set()
    empty_targets = 0
    rejected = {}
    suspect = {}

    for path in chunk_files:
        for rec in _iter_jsonl(path):
            if rec.get(_META_KEY) == "meta":
                continue
            item_id = str(rec.get("item_id") or "")
            target = (rec.get("target") or "").strip()
            if not item_id:
                continue
            if not target:
                empty_targets += 1
                continue
            if item_id not in scan_index:
                unknown_ids.add(item_id)
                continue
            reason, fatal = looks_untranslated(rec.get("source") or "", target)
            if reason and fatal:
                rejected.setdefault(item_id, (reason, path.name))
                continue
            if reason:
                suspect.setdefault(item_id, (reason, path.name))
            previous = translations.get(item_id)
            if previous is not None and previous != target:
                conflicts.append((item_id, origin[item_id], path.name))
                continue
            translations[item_id] = target
            origin[item_id] = path.name

    return {
        "translations": translations,
        "origin": origin,
        "conflicts": conflicts,
        "unknown_ids": unknown_ids,
        "empty_targets": empty_targets,
        "rejected": rejected,
        "suspect": suspect,
    }


def build_rows(translations, scan_index):
    """Traducoes -> rows do applier, agrupadas por arquivo relativo posix."""
    rows_by_file = {}
    for item_id, target in translations.items():
        row = scan_index[item_id]
        rel_file = str(row.get("file") or "").replace("\\", "/")
        if not rel_file:
            continue
        rows_by_file.setdefault(rel_file, []).append(
            {
                "item_id": item_id,
                "line": row.get("line") or 0,
                "source_key": row.get("source_key") or "",
                "encoding": row.get("encoding") or "",
                "text": row.get("text") or "",
                "translated": target,
            }
        )
    return rows_by_file


def write_report(out_dir, audits, scan_index, translations, rejected=None, suspect=None):
    """Grava translation_report.csv no mesmo formato do pipeline principal.

    As traducoes barradas e as suspeitas entram tambem, com status
    ``rejected``/``suspect``: um item que nao foi para o jogo precisa
    continuar visivel no relatorio.
    """
    rejected = rejected or {}
    suspect = suspect or {}
    report_path = Path(out_dir) / REPORT_CSV
    with report_path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for audit in audits:
            item_id = audit.get("item_id") or ""
            row = scan_index.get(item_id, {})
            writer.writerow(
                {
                    "item_id": item_id,
                    "status": audit.get("status") or "",
                    "file": audit.get("file") or "",
                    "line": audit.get("line") or 0,
                    "source_key": audit.get("source_key") or "",
                    "source": row.get("text") or "",
                    "translated": translations.get(item_id, ""),
                    "notes": "; ".join(audit.get("notes") or []),
                }
            )
        for item_id, (reason, _where) in sorted(rejected.items()):
            row = scan_index.get(item_id, {})
            writer.writerow(
                {
                    "item_id": item_id,
                    "status": "rejected",
                    "file": str(row.get("file") or "").replace("\\", "/"),
                    "line": row.get("line") or 0,
                    "source_key": row.get("source_key") or "",
                    "source": row.get("text") or "",
                    "translated": "",
                    "notes": reason,
                }
            )
        for item_id, (reason, _where) in sorted(suspect.items()):
            row = scan_index.get(item_id, {})
            writer.writerow(
                {
                    "item_id": item_id,
                    "status": "suspect",
                    "file": str(row.get("file") or "").replace("\\", "/"),
                    "line": row.get("line") or 0,
                    "source_key": row.get("source_key") or "",
                    "source": row.get("text") or "",
                    "translated": translations.get(item_id, ""),
                    "notes": reason,
                }
            )
    return report_path


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Consolida chunks JSONL do fluxo MCP em copias traduzidas."
    )
    parser.add_argument("--scan", required=True, help="scan.jsonl do jogo")
    parser.add_argument("--chunks-dir", required=True, help="pasta com os chunk_*.jsonl")
    parser.add_argument("--game-root", required=True, help="raiz do jogo (somente leitura)")
    parser.add_argument("--out-dir", required=True, help="onde gravar as copias traduzidas")
    parser.add_argument(
        "--dry-run", action="store_true", help="so relatar; nao escreve em --out-dir"
    )
    args = parser.parse_args(argv)

    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    scan_path = Path(args.scan)
    chunks_dir = Path(args.chunks_dir)
    game_root = Path(args.game_root)
    out_dir = Path(args.out_dir)

    if not scan_path.is_file():
        print("ERRO: scan nao encontrado: %s" % scan_path)
        return 2
    if not chunks_dir.is_dir():
        print("ERRO: pasta de chunks nao encontrada: %s" % chunks_dir)
        return 2
    if not game_root.is_dir():
        print("ERRO: raiz do jogo nao encontrada: %s" % game_root)
        return 2
    if out_dir.resolve() == game_root.resolve():
        print("ERRO: --out-dir nao pode ser a raiz do jogo (protecao dos originais)")
        return 2

    scan_index = load_scan(scan_path)
    chunk_files = collect_chunk_files(chunks_dir)
    collected = collect_translations(chunk_files, scan_index)
    translations = collected["translations"]

    print("scan: %d itens" % len(scan_index))
    print("arquivos de traducao lidos: %d" % len(chunk_files))
    print("pares tradutiveis unicos: %d" % len(translations))
    print("alvos vazios ignorados: %d" % collected["empty_targets"])
    print("conflitos entre fontes: %d" % len(collected["conflicts"]))
    for item_id, first, second in collected["conflicts"][:10]:
        print("  CONFLITO %s: %s vs %s" % (item_id, first, second))
    print("item_id fora do scan: %d" % len(collected["unknown_ids"]))

    rejected = collected["rejected"]
    if rejected:
        print("traducoes barradas (seriam gravadas ainda em japones): %d" % len(rejected))
        for item_id, (reason, where) in sorted(rejected.items())[:15]:
            print("  BARRADA %s [%s] %s" % (item_id, where, reason))

    suspect = collected["suspect"]
    if suspect:
        print("traducoes suspeitos (aplicadas, masSEM letra latina): %d" % len(suspect))
        for item_id, (reason, where) in sorted(suspect.items())[:15]:
            print("  SUSPEITA %s [%s] %s" % (item_id, where, reason))

    if not translations:
        print("ERRO: nenhuma traducao utilizavel; nada a fazer.")
        return 3

    rows_by_file = build_rows(translations, scan_index)
    print("arquivos do jogo a gerar: %d" % len(rows_by_file))

    if args.dry_run:
        print("DRY RUN: nada foi escrito.")
        return 0

    out_dir.mkdir(parents=True, exist_ok=True)
    audits = appliers.apply_to_copy(rows_by_file, game_root, out_dir)

    report_path = write_report(
        out_dir, audits, scan_index, translations, rejected=rejected, suspect=suspect
    )

    by_status = {}
    for audit in audits:
        by_status[audit.get("status") or "?"] = by_status.get(
            audit.get("status") or "?", 0
        ) + 1
    for status in sorted(by_status):
        print("status %-14s %d" % (status, by_status[status]))

    generated = sum(1 for p in out_dir.rglob("*") if p.is_file())
    print("arquivos gerados em %s: %d" % (out_dir, generated))
    print("relatorio: %s" % report_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
