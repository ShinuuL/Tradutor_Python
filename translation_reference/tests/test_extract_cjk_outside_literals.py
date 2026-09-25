# -*- coding: utf-8 -*-
"""Testes de CJK fora de literais no extrator de texto."""
import shutil
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS_DIR = HERE.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import extract_non_english_text as ext  # noqa: E402


WORK = HERE / "tmp_extract_cjk_outside_literals"


class CjkOutsideLiteralScanTests(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(WORK, ignore_errors=True)
        WORK.mkdir(parents=True)
        self.path = WORK / "sample.lua"
        self.root = WORK

    def tearDown(self):
        shutil.rmtree(WORK, ignore_errors=True)

    def scan_line(self, line):
        self.path.write_text(line + "\n", encoding="utf-8")
        return list(ext.scan_file(self.path, self.root))

    def test_lua_comment_with_cjk_is_one_row_with_outside_reason(self):
        line = "-- 日本語コメント"

        rows = self.scan_line(line)

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["text"], line)
        self.assertEqual(rows[0]["line"], 1)
        self.assertEqual(rows[0]["extension"], ".lua")
        self.assertIn("cjk_outside_string", rows[0]["reason"])
        self.assertIn("cjk", rows[0]["reason"])

    def test_cjk_glued_to_code_and_literal_is_partitioned(self):
        rows = self.scan_line('local 名 = "日本語" + 続')

        # O texto emitido e sempre stripped para deduplicar e localizar a origem no applier.
        # O gate de ruido permanece uniforme; cjk_outside_string fica somente no reason.
        self.assertEqual(
            [(row["text"], row["reason"]) for row in rows],
            [
                ("local 名 =", "cjk,cjk_outside_string"),
                ("日本語", "cjk"),
                ("+ 続", "cjk,cjk_outside_string"),
            ],
        )
        self.assertTrue(all(row["line"] == 1 for row in rows))
        self.assertTrue(all(row["extension"] == ".lua" for row in rows))

    def test_url_with_cjk_outside_string_is_filtered_as_noise(self):
        rows = self.scan_line("https://example.test/日本語")

        self.assertEqual(rows, [])

    def test_cjk_inside_literal_does_not_get_outside_reason(self):
        rows = self.scan_line('label = "日本語"')

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["text"], "日本語")
        self.assertEqual(rows[0]["reason"], "cjk")
        self.assertNotIn("cjk_outside_string", rows[0]["reason"])

    def test_line_without_literals_keeps_one_row_and_adds_reason(self):
        line = "flag = 日本語"

        rows = self.scan_line(line)

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["text"], line)
        self.assertEqual(rows[0]["reason"], "cjk,cjk_outside_string")


if __name__ == "__main__":
    unittest.main()
