# -*- coding: utf-8 -*-
"""Testes da medicao de cobertura (``scan_coverage.py``).

A medicao ja produziu numeros falsos duas vezes, por motivos diferentes, e
os dois casos estao fixados aqui:

1. carregar so um arquivo dos 231 que o scan cobre, o que fez "15.425 itens
   irresolviveis" ser na verdade so a falta dos outros 230 arquivos;
2. reler e redecodificar o mesmo JSON gigante uma vez por item, o que levava
   a medicao a ultrapassar 15 minutos.
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import scan_coverage  # noqa: E402


class ScanCoverageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "game"
        (self.root / "www" / "data").mkdir(parents=True)
        (self.root / "www" / "data" / "CommonEvents.json").write_text(
            json.dumps([{"name": "共通", "list": [{"message1": "翻訳A"}]}]),
            encoding="utf-8",
        )
        (self.root / "www" / "data" / "Map001.json").write_text(
            json.dumps([{"events": [None, {"name": "看板のA"}]}]), encoding="utf-8"
        )
        # newline="" para nao deixar o Windows translatingo \n e mudando a
        # contagem de linhas que o item por linha depende.
        (self.root / "readme.txt").write_text(
            "これは\nテストの\n", encoding="utf-8-sig", newline=""
        )

        self.records = [
            self._rec("T1", "www/data/CommonEvents.json", "$[0].name", "共通"),
            self._rec(
                "T2", "www/data/CommonEvents.json", "$[0].list[0].message1", "翻訳A"
            ),
            self._rec("T3", "www/data/Map001.json", "$[0].events[1].name", "看板のA"),
            # Item sem source_key: enderecado por linha.
            self._rec("T4", "readme.txt", "", "これは", line=1),
            self._rec("T5", "readme.txt", "", "テストの", line=2),
        ]
        self.scan = Path(self.tmp.name) / "scan.jsonl"
        self.scan.write_text(
            "\n".join(json.dumps(r, ensure_ascii=False) for r in self.records),
            encoding="utf-8",
        )

    def tearDown(self):
        self.tmp.cleanup()

    @staticmethod
    def _rec(item_id, rel, key, text, line=0):
        return {
            "item_id": item_id,
            "file": rel,
            "source_key": key,
            "text": text,
            "line": line,
            "extension": Path(rel).suffix,
            "encoding": "utf-8-sig",
            "reason": "cjk",
        }

    def _statuses(self):
        rows = scan_coverage.measure(self.scan, self.root)
        return {row["item_id"]: row["status"] for row in rows}

    def test_resolves_every_file_the_scan_covers(self):
        """Todos os itens resolvem: nenhum arquivo pode ser esquecido."""
        self.assertEqual(
            self._statuses(),
            {
                "T1": "pending",
                "T2": "pending",
                "T3": "pending",
                "T4": "pending",
                "T5": "pending",
            },
        )

    def test_item_addressed_by_line_is_measured(self):
        rows = {r["item_id"]: r for r in scan_coverage.measure(self.scan, self.root)}
        self.assertEqual(rows["T4"]["current_text"], "これは")
        self.assertTrue(rows["T4"]["current_has_cjk"])
        self.assertEqual(rows["T5"]["current_text"], "テストの")

    def test_changed_leaf_counts_as_translated(self):
        data = json.loads(
            (self.root / "www" / "data" / "Map001.json").read_text(encoding="utf-8")
        )
        data[0]["events"][1]["name"] = "Sign A"
        (self.root / "www" / "data" / "Map001.json").write_text(
            json.dumps(data), encoding="utf-8"
        )
        self.assertEqual(self._statuses()["T3"], "translated")

    def test_dead_path_is_reported_not_guessed(self):
        broken = self._rec("T9", "www/data/Map001.json", "$[0].events[7].name", "x")
        self.scan.write_text(json.dumps(broken, ensure_ascii=False), encoding="utf-8")
        rows = scan_coverage.measure(self.scan, self.root)
        self.assertEqual(rows[0]["status"], "unresolved")
        self.assertIn("nao resolve", rows[0]["detail"])

    def test_missing_file_is_absent(self):
        gone = self._rec("T8", "www/data/Nope.json", "$[0].name", "x")
        self.scan.write_text(json.dumps(gone, ensure_ascii=False), encoding="utf-8")
        rows = scan_coverage.measure(self.scan, self.root)
        self.assertEqual(rows[0]["status"], "absent")

    def test_each_file_is_decoded_once(self):
        """Reaproveitar o arquivo ja lido: o gargalo era o custo por item."""
        calls = {"n": 0}
        original = scan_coverage._read_json

        def counting(path, encoding):
            calls["n"] += 1
            return original(path, encoding)

        scan_coverage._read_json = counting
        try:
            scan_coverage.measure(self.scan, self.root)
        finally:
            scan_coverage._read_json = original
        # 2 arquivos JSON no fixture => 2 leituras, nao uma por item.
        self.assertEqual(calls["n"], 2)

    def test_write_outputs_reports_and_summary(self):
        rows = scan_coverage.measure(self.scan, self.root)
        out = Path(self.tmp.name) / "out"
        counts, coverage, total, resolved, jsonl, summary = scan_coverage.write_outputs(
            rows, out
        )
        self.assertEqual(total, 5)
        self.assertEqual(counts["pending"], 5)
        self.assertEqual(resolved, 5)
        self.assertEqual(coverage, 0.0)
        self.assertTrue(jsonl.is_file())
        text = summary.read_text(encoding="utf-8")
        self.assertIn("Itens no scan: **5**", text)
        self.assertIn("Pendentes: **5**", text)


if __name__ == "__main__":
    unittest.main()
