"""Leitura e escrita de app.asar sem dependencias externas.

O arquivo original e sempre aberto em modo binario de leitura. A escrita
exige um caminho de destino explicito diferente do original.
"""

from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path
from typing import Any, Iterator

__all__ = ["read_header", "iter_entries", "read_entry", "write_asar"]

BLOCK_SIZE = 4 * 1024 * 1024


def read_header(path: Path) -> tuple[dict[str, Any], int]:
    """Devolve (header JSON, offset absoluto onde comecam os dados)."""
    with path.open("rb") as fh:
        prefix = fh.read(16)
        if len(prefix) < 16:
            raise ValueError("asar muito curto para conter cabecalho")
        header_size, first, second, third = struct.unpack("<IIII", prefix)
        if header_size != 4 or not (first >= second >= third):
            raise ValueError("cabecalho asar invalido")
        raw = fh.read(third)
    header = json.loads(raw.decode("utf-8"))
    return header, 16 + third


def iter_entries(node: dict[str, Any], prefix: str = "") -> Iterator[tuple[str, dict[str, Any]]]:
    """Percorre a arvore e devolve (caminho, entrada) para cada arquivo."""
    for name, entry in node.get("files", {}).items():
        path = f"{prefix}/{name}"
        children = entry.get("files")
        if children is not None:
            yield from iter_entries({"files": children}, path)
        else:
            yield path, entry


def read_entry(fh: Any, base: int, entry: dict[str, Any]) -> bytes:
    """Le os bytes de uma entrada usando o offset relativo ao bloco de dados."""
    fh.seek(base + int(entry["offset"]))
    return fh.read(int(entry["size"]))


def _integrity(data: bytes) -> dict[str, Any]:
    blocks = [
        hashlib.sha256(data[i : i + BLOCK_SIZE]).hexdigest()
        for i in range(0, len(data), BLOCK_SIZE)
    ] or [hashlib.sha256(b"").hexdigest()]
    return {
        "algorithm": "SHA256",
        "hash": hashlib.sha256(data).hexdigest(),
        "blockSize": BLOCK_SIZE,
        "blocks": blocks,
    }


def _clone_with_replacements(
    node: dict[str, Any], replacements: dict[str, bytes], prefix: str = ""
) -> dict[str, Any]:
    """Copia o header e atualiza tamanho/hash apenas dos arquivos substituidos."""
    out: dict[str, Any] = {}
    for key, value in node.items():
        if key != "files":
            out[key] = value
            continue
        new_files: dict[str, Any] = {}
        for name, entry in value.items():
            path = f"{prefix}/{name}"
            if "files" in entry:
                new_files[name] = _clone_with_replacements(entry, replacements, path)
            else:
                new_entry = dict(entry)
                data = replacements.get(path)
                if data is not None:
                    new_entry["size"] = len(data)
                    new_entry["integrity"] = _integrity(data)
                new_files[name] = new_entry
        out["files"] = new_files
    return out


def _assign_offsets(node: dict[str, Any], cursor: int = 0) -> int:
    """Atribui offsets sequenciais na ordem da arvore e devolve o tamanho final."""
    for entry in node.get("files", {}).values():
        if "files" in entry:
            cursor = _assign_offsets(entry, cursor)
        else:
            entry["offset"] = str(cursor)
            cursor += int(entry["size"])
    return cursor


def write_asar(
    source: Path,
    dest: Path,
    replacements: dict[str, bytes],
    header: dict[str, Any] | None = None,
) -> int:
    """Grava um asar novo em ``dest`` com os arquivos substituidos.

    Os offsets e hashes sao recalculados. O original nunca e aberto para
    escrita. Devolve o tamanho do arquivo gravado.
    """
    if source.resolve() == dest.resolve():
        raise ValueError("destino nao pode ser o arquivo original")
    if header is None:
        header, old_base = read_header(source)
    else:
        _, old_base = read_header(source)

    old_entries = dict(iter_entries(header))
    new_header = _clone_with_replacements(header, replacements)
    _assign_offsets(new_header)

    raw = json.dumps(new_header, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    prefix = struct.pack("<IIII", 4, len(raw) + 8, len(raw) + 4, len(raw))
    dest.parent.mkdir(parents=True, exist_ok=True)

    with source.open("rb") as original, dest.open("wb") as output:
        output.write(prefix)
        output.write(raw)
        for path, entry in iter_entries(new_header):
            data = replacements.get(path)
            if data is None:
                data = read_entry(original, old_base, old_entries[path])
            output.write(data)
    return dest.stat().st_size
