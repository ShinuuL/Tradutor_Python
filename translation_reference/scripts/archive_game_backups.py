# -*- coding: utf-8 -*-
"""Arquiva os .bak ja presentes no jogo antes de um novo apply.

O Lulumachi tem ~170 ``.bak`` de um apply anterior (06/09/2026) sem manifesto
registrado. Como nao ha estado protegido no manifesto, o ``apply`` trata o
``.bak`` como orfao e aborta: ele compara o hash do jogo com o do proprio
``.bak``, e os dois diferem porque o jogo ja foi traduzido.

Para destravar o apply sem perder o original puro, este script copia cada
``.bak`` para dentro do projeto e grava o sha256 de cada par. O ``.bak`` do
jogo so pode ser removido depois que a copia for conferida byte a byte.

Nao escreve no jogo: apenas le e copia para ``--out-dir``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

MANIFEST = "bak_archive_manifest.json"


def sha256_of(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Copia os .bak do jogo para dentro do projeto e confere o sha256."
    )
    parser.add_argument("--game-root", required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args(argv)

    game_root = Path(args.game_root)
    out_dir = Path(args.out_dir)
    if not game_root.is_dir():
        print("ERRO: raiz do jogo nao encontrada: %s" % game_root)
        return 2

    baks = sorted(p for p in game_root.rglob("*.bak") if p.is_file())
    if not baks:
        print("nenhum .bak encontrado em %s" % game_root)
        return 0

    out_dir.mkdir(parents=True, exist_ok=True)
    entries = []
    mismatches = []

    for bak in baks:
        rel = bak.relative_to(game_root).as_posix()
        dest = out_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        before = sha256_of(bak)
        dest.write_bytes(bak.read_bytes())
        after = sha256_of(dest)
        if before != after:
            mismatches.append(rel)
        entries.append(
            {"file": rel, "bytes": bak.stat().st_size, "sha256": before, "copied": after}
        )

    manifest = {"game_root": str(game_root.resolve()), "entries": entries}
    (out_dir / MANIFEST).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    total = sum(e["bytes"] for e in entries)
    print(".bak arquivados: %d (%d bytes)" % (len(entries), total))
    print("divergencias na copia: %d" % len(mismatches))
    for rel in mismatches:
        print("  DIVERGENTE %s" % rel)
    print("manifesto: %s" % (out_dir / MANIFEST))
    return 0 if not mismatches else 2


if __name__ == "__main__":
    raise SystemExit(main())
