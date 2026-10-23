# -*- coding: utf-8 -*-
"""Aplicação/restauração na árvore do JOGO REAL.

Diferença com appliers.py:
- appliers.py = gera cópias traduzidas por formato (não toca no jogo)
- game_apply.py = copia para a árvore do JOGO, com `.bak`, manifesto e sha256 (só com aprovação)

Contém: load_manifest, normalize_manifest_entries, cmd_apply, cmd_restore e CLIs correspondentes.
"""

import argparse
import hashlib
import json
import os
import time
from pathlib import Path

from tradutordgames.core import (
    CliError,
    CommandResult,
    MANIFEST_ENTRY_FIELDS,
    MANIFEST_NAME,
    NON_GAME_FILES,
    NON_GAME_DIRS,
    REPORT_CSV,
    REPORT_MD,
    _ascii,
    _atomic_write_text,
    _canonical_path,
    _emit_command_result,
    _legacy_or_result,
    _now_iso,
    _safe_game_path,
    _same_path,
    sha256_of,
)
from tradutordgames.events import add_events_jsonl_argument, writer_from_args


__all__ = [
    "load_manifest",
    "normalize_manifest_entries",
    "cmd_apply",
    "cmd_restore",
    "cmd_apply_cli",
    "cmd_restore_cli",
]


def load_manifest(path):
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    return doc if isinstance(doc, dict) else None


def normalize_manifest_entries(doc):
    """Normaliza e deduplica entradas do manifesto (migrador leve)."""

    result = []
    by_key = {}
    changed = False
    for entry in doc.get("entries") or []:
        if not isinstance(entry, dict) or not entry.get("file"):
            changed = True  # entrada corrompida/sem arquivo: descartada
            continue
        bak_raw = str(entry.get("bak") or "")
        if not bak_raw:
            result.append(dict(entry))
            continue
        norm = dict(entry)
        norm["bak"] = _canonical_path(bak_raw)
        key = os.path.normcase(norm["bak"])
        idx = by_key.get(key)
        if idx is None:
            by_key[key] = len(result)
            result.append(norm)
            if norm != entry:
                changed = True
            continue
        changed = True  # duplicata canonica: manter somente a mais recente
        try:
            prev_ts = float(result[idx].get("ts") or 0.0)
            cur_ts = float(norm.get("ts") or 0.0)
        except (TypeError, ValueError):
            prev_ts, cur_ts = 0.0, -1.0
        if cur_ts >= prev_ts:
            result[idx] = norm
    return result, changed


def _merge_manifest_entries(old_entries, plan, finalize=False):
    """Funde o estado da aplicacao atual nas entradas do manifesto."""

    merged = [dict(entry) for entry in old_entries]
    index_by_file = {}
    for index, entry in enumerate(merged):
        index_by_file.setdefault(str(entry.get("file")), index)

    for entry in plan:
        fields = {key: entry[key] for key in MANIFEST_ENTRY_FIELDS if key in entry}
        after = str(entry.get("_sha256_after") or "")
        index = index_by_file.get(str(entry["file"])) if entry.get("_registered") else None
        if index is not None:
            updated = dict(merged[index])
            updated.update(fields)
            if after:
                updated["sha256_after"] = after
            elif finalize:
                updated.pop("sha256_after", None)
            merged[index] = updated
            continue
        if after:
            fields["sha256_after"] = after
        merged.append(fields)
    return merged

    parser = argparse.ArgumentParser(
        prog="python -m tradutordgames.pipeline apply",
        description=(
            "Copia os arquivos traduzidos por cima do jogo, criando backup "
            ".bak byte-identico e applied_manifest.json."
        ),
    )
    parser.add_argument(
        "--translated-dir", required=True, help="Pasta com os arquivos traduzidos."
    )
    parser.add_argument(
        "--game-root", required=True, help="Raiz do jogo que recebera as traducoes."
    )
    parser.add_argument(
        "--approved-snapshot-manifest",
        default=None,
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--approved-snapshot-hash",
        default=None,
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--i-approve-write-game-files",
        action="store_true",
        help="Aprovacao obrigatoria para escrever nos arquivos do jogo.",
    )
    add_events_jsonl_argument(parser)
    args = parser.parse_args(argv)
    events = writer_from_args(args)
    result = cmd_apply(
        args.translated_dir,
        args.game_root,
        args.i_approve_write_game_files,
        return_result=True,
        approved_snapshot_manifest=args.approved_snapshot_manifest,
        approved_snapshot_hash=args.approved_snapshot_hash,
        artifact_callback=lambda kind, path: events.emit(
            "artifact", kind=kind, path=str(path)
        ),
    )
    _emit_command_result(events, result, emit_artifacts=False)
    return result.exit_code


def cmd_restore_cli(argv):
    parser = argparse.ArgumentParser(
        prog="python -m tradutordgames.pipeline restore",
        description="Restaura os originais do jogo a partir dos .bak do manifesto.",
    )
    parser.add_argument(
        "--manifest", required=True, help="Caminho do applied_manifest.json."
    )
    parser.add_argument(
        "--approved-snapshot-manifest",
        default=None,
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--approved-snapshot-hash",
        default=None,
        help=argparse.SUPPRESS,
    )
    add_events_jsonl_argument(parser)
    args = parser.parse_args(argv)
    events = writer_from_args(args)
    result = cmd_restore(
        args.manifest,
        return_result=True,
        approved_snapshot_manifest=args.approved_snapshot_manifest,
        approved_snapshot_hash=args.approved_snapshot_hash,
        artifact_callback=lambda kind, path: events.emit(
            "artifact", kind=kind, path=str(path)
        ),
    )
    _emit_command_result(events, result, emit_artifacts=False)
    return result.exit_code
