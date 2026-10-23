"""Primitivas compartilhadas do TradutorDGames.

Este módulo reagrupa constantes e funções neutras usadas tanto pelo lado
de apply/restore (escrita no jogo) quanto pelo lado de relatório/seleção/TM.
É um módulo de apoio à refatoração mecânica (Etapa 3a): a lógica não foi
alterada, apenas movida.
"""
from __future__ import annotations

import hashlib
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional, Sequence


class CliError(Exception):
    """Erro de entrada/uso com código de saída específico."""

    def __init__(self, message: str, exit_code: int = 2) -> None:
        super().__init__(message)
        self.exit_code = exit_code


class CommandResult:
    """Resultado estruturado de um subcomando."""

    def __init__(
        self,
        exit_code: int,
        counts: Optional[dict[str, int]] = None,
        artifacts: Optional[list[dict[str, Any]]] = None,
        message: str = "",
    ) -> None:
        self.exit_code = exit_code
        self.counts = counts or {}
        self.artifacts = artifacts or []
        self.message = message


def _legacy_or_result(result: Any) -> int:
    return result if isinstance(result, int) else result.exit_code


def _emit_command_result(
    writer,
    event: str,
    exit_code: int,
    counts: dict[str, int],
    artifacts: list[dict[str, Any]],
    message: str = "",
    **extra: Any,
) -> None:
    if not writer:
        return
    payload: dict[str, Any] = {
        "event": event,
        "exit_code": exit_code,
        "counts": counts,
        "artifacts": artifacts,
        "message": message,
    }
    payload.update(extra)
    writer.emit(payload)


def _ascii(s: str) -> str:
    return s.encode("ascii", "replace").decode("ascii")


def _now_iso() -> str:
    return datetime.fromtimestamp(time.time()).isoformat(timespec="seconds")


def _accepts_kwarg(func: Callable[..., Any], kw: str) -> bool:
    try:
        from inspect import signature

        return kw in signature(func).parameters
    except Exception:
        return False


def _supports_on_progress(func: Callable[..., Any]) -> bool:
    return _accepts_kwarg(func, "on_progress")


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(64 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _atomic_write_text(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _safe_game_path(game_root: Path, relative: str) -> Path:
    base = game_root.resolve()
    p = (base / relative).resolve()
    try:
        p.relative_to(base)
    except Exception:
        raise CliError(f"Path traversal detectado: {relative}", exit_code=2)
    return p


def _canonical_path(p: str | Path) -> str:
    try:
        return str(Path(p).resolve())
    except Exception:
        return str(Path(p))


def _same_path(a: str | Path, b: str | Path) -> bool:
    try:
        return Path(_canonical_path(a)).resolve().samefile(Path(_canonical_path(b)).resolve())
    except Exception:
        return _canonical_path(a).lower() == _canonical_path(b).lower()


REPORT_CSV = "translation_report.csv"
REPORT_MD = "translation_report.md"
MANIFEST_NAME = "applied_manifest.json"
NON_GAME_FILES = frozenset({REPORT_CSV, REPORT_MD, MANIFEST_NAME})
NON_GAME_DIRS = frozenset({"_mcp_chunks"})
STATUS_ORDER = ("tm_hit", "llm", "needs_review", "failed")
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
MANIFEST_ENTRY_FIELDS = ("file", "bak", "sha256_before", "ts")


__all__ = [
    "CliError",
    "CommandResult",
    "_legacy_or_result",
    "_emit_command_result",
    "_ascii",
    "_now_iso",
    "_accepts_kwarg",
    "_supports_on_progress",
    "sha256_of",
    "_atomic_write_text",
    "_safe_game_path",
    "_canonical_path",
    "_same_path",
    "REPORT_CSV",
    "REPORT_MD",
    "MANIFEST_NAME",
    "NON_GAME_FILES",
    "NON_GAME_DIRS",
    "STATUS_ORDER",
    "CSV_FIELDS",
    "MANIFEST_ENTRY_FIELDS",
]
