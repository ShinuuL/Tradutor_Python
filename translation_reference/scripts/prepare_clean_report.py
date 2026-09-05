"""Create a new, empty translation report from a complete scan of originals.

Never consumes an older translation report or writes to the game directory.
The destination must not exist, preventing accidental replacement of a report.
"""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from lib import appliers
from translate_game_text import CSV_FIELDS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True)
    parser.add_argument("--project", required=True)
    args = parser.parse_args()
    root = Path(args.root).resolve(strict=True)
    project = Path(args.project).resolve()
    if project == root or project.is_relative_to(root) or root.is_relative_to(project):
        parser.error("O projeto de saida deve ficar separado da raiz do jogo.")
    if project.exists():
        parser.error("O destino ja existe; nenhum relatorio foi sobrescrito.")
    project.mkdir(parents=True, exist_ok=False)
    scan = project / "scan.jsonl"
    subprocess.run(
        [sys.executable, str(Path(__file__).with_name("extract_non_english_text.py")),
         str(root), "--out", str(scan), "--max-file-mb", "64",
         "--context", str(64 * 1024 * 1024), "--batch-size", "500", "--skip-plugin-js"],
        check=True,
    )
    with scan.open(encoding="utf-8-sig") as handle:
        rows = [json.loads(line) for line in handle if line.strip()]
    if not rows or len({row["item_id"] for row in rows}) != len(rows):
        raise ValueError("Varredura vazia ou IDs duplicados.")
    hashes = {}
    documents = {}
    checked_json = 0
    for row in rows:
        source = root.joinpath(*row["file"].replace("\\", "/").split("/")).resolve(strict=True)
        if not source.is_relative_to(root):
            raise ValueError("Arquivo fora da raiz: " + row["file"])
        if row["file"] not in hashes:
            raw = source.read_bytes()
            hashes[row["file"]] = hashlib.sha256(raw).hexdigest()
            if row["source_key"] and source.suffix.lower() == ".json":
                documents[row["file"]] = json.loads(raw.decode(row["encoding"]))
        if row["source_key"] and row["file"] in documents:
            value = appliers._walk(documents[row["file"]], appliers.parse_source_key(row["source_key"]))
            if not isinstance(value, str) or value.strip() != row["text"]:
                raise ValueError("Texto incompleto ou destino divergente: " + row["item_id"])
            checked_json += 1
    output = project / "traduzido"
    output.mkdir(exist_ok=False)
    report = output / "translation_report.csv"
    with report.open("x", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({
                "item_id": row["item_id"], "status": "pending", "file": row["file"],
                "line": row["line"], "source_key": row["source_key"], "source": row["text"],
                "translated": "", "notes": "Aguardando nova traducao a partir do original.",
            })
    with report.open(newline="", encoding="utf-8-sig") as handle:
        actual = list(csv.DictReader(handle))
    assert len(actual) == len(rows)
    for expected, saved in zip(rows, actual):
        assert saved["item_id"] == expected["item_id"]
        assert saved["source"] == expected["text"]
        assert saved["file"] == expected["file"]
        assert saved["source_key"] == expected["source_key"]
        assert saved["status"] == "pending" and not saved["translated"]
    manifest = {
        "root": str(root), "scan": str(scan), "report": str(report),
        "entries": len(rows), "unique_texts": len({row["text"] for row in rows}),
        "json_entries_checked_against_original": checked_json,
        "scan_sha256": hashlib.sha256(scan.read_bytes()).hexdigest(),
        "report_sha256": hashlib.sha256(report.read_bytes()).hexdigest(),
        "original_sha256_by_file": hashes,
        "reused_translations": 0,
    }
    (project / "preparation_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    (output / "translation_report.md").write_text(
        "# Relatorio novo de traducao\n\n"
        f"- Origem: {scan}\n- Raiz do jogo: {root}\n"
        f"- Pendentes: {len(rows)}\n- Traducoes reaproveitadas: 0\n"
        "- Nenhuma copia de arquivo do jogo foi traduzida nesta etapa.\n"
        f"- Entradas JSON conferidas com o original: {checked_json}\n",
        encoding="utf-8",
    )
    print(json.dumps({key: value for key, value in manifest.items()
                      if key != "original_sha256_by_file"}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
