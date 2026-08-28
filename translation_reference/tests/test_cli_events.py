import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock


HERE = Path(__file__).resolve().parent
SCRIPTS_DIR = HERE.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from cli_events import CliEventWriter  # noqa: E402
import extract_non_english_text as extractor  # noqa: E402
import translate_game_text as translator  # noqa: E402


class CliEventWriterTests(unittest.TestCase):
    def test_emit_writes_one_compact_versioned_json_object(self):
        output = io.StringIO()

        CliEventWriter(True, output).emit("progress", completed=2, total=5)

        self.assertEqual(
            output.getvalue(),
            '{"schemaVersion":1,"event":"progress","completed":2,"total":5}\n',
        )
        self.assertEqual(
            json.loads(output.getvalue()),
            {
                "schemaVersion": 1,
                "event": "progress",
                "completed": 2,
                "total": 5,
            },
        )

    def test_emit_preserves_utf8_characters(self):
        output = io.StringIO()

        CliEventWriter(True, output).emit("log", message="ação concluída")

        self.assertIn("ação concluída", output.getvalue())

    def test_disabled_writer_produces_no_output(self):
        output = io.StringIO()

        CliEventWriter(False, output).emit("summary", outcome="succeeded")

        self.assertEqual(output.getvalue(), "")

    def test_reserved_schema_version_cannot_be_overwritten(self):
        with self.assertRaises(ValueError):
            CliEventWriter(True, io.StringIO()).emit(
                "summary", schemaVersion=2
            )


class CliEventsIntegrationTests(unittest.TestCase):
    def _write_scan(self, work):
        game_root = work / "game"
        game_root.mkdir()
        (game_root / "story.txt").write_text("こんにちは\n", encoding="utf-8")
        scan_path = work / "scan.jsonl"
        scan_path.write_text(
            json.dumps(
                {
                    "item_id": "T000001",
                    "root": str(game_root),
                    "file": "story.txt",
                    "line": 1,
                    "source_key": "",
                    "text": "こんにちは",
                },
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )
        tm_path = work / "tm.jsonl"
        tm_path.write_text(
            json.dumps({"source": "こんにちは", "target": "Hello"}) + "\n",
            encoding="utf-8",
        )
        return game_root, scan_path, tm_path

    def _run_scanner(self, argv):
        output = io.StringIO()
        with mock.patch.object(sys, "argv", ["extract_non_english_text.py"] + argv):
            with redirect_stdout(output):
                extractor.main()
        return output.getvalue()

    def _event_lines(self, output):
        return [
            json.loads(line)
            for line in output.splitlines()
            if line.startswith('{"schemaVersion":')
        ]

    def test_events_flag_is_opt_in_for_scanner_and_all_translator_modes(self):
        with tempfile.TemporaryDirectory() as raw_work:
            work = Path(raw_work)
            game_root, scan_path, tm_path = self._write_scan(work)

            scanner_args = [
                str(game_root),
                "--out",
                str(work / "scanner-report"),
            ]
            legacy_scanner = self._run_scanner(scanner_args)
            self.assertEqual(self._event_lines(legacy_scanner), [])

            event_scanner = self._run_scanner(scanner_args + ["--events-jsonl"])
            self.assertTrue(
                any(event["event"] == "summary" for event in self._event_lines(event_scanner))
            )

            modes = [
                (
                    "translate",
                    [
                        str(scan_path),
                        "--out-dir",
                        str(work / "translated"),
                        "--tm",
                        str(tm_path),
                        "--dry-run",
                    ],
                    0,
                ),
                (
                    "retry",
                    [
                        "retry",
                        "--scan",
                        str(scan_path),
                        "--out-dir",
                        str(work / "missing-retry-report"),
                    ],
                    2,
                ),
                (
                    "no-tokens",
                    [
                        "no-tokens",
                        "--scan",
                        str(scan_path),
                        "--out-dir",
                        str(work / "no-tokens"),
                        "--engine-name",
                        "test-game",
                    ],
                    1,
                ),
                (
                    "low-cost",
                    [
                        "low-cost",
                        "--scan",
                        str(scan_path),
                        "--out-dir",
                        str(work / "low-cost"),
                    ],
                    0,
                ),
                (
                    "apply",
                    [
                        "apply",
                        "--translated-dir",
                        str(work / "missing-translated"),
                        "--game-root",
                        str(game_root),
                    ],
                    3,
                ),
                (
                    "restore",
                    ["restore", "--manifest", str(work / "missing-manifest.json")],
                    2,
                ),
            ]
            for mode, argv, expected_code in modes:
                with self.subTest(mode=mode, events_jsonl=False):
                    legacy_output = io.StringIO()
                    with redirect_stdout(legacy_output):
                        self.assertEqual(translator.main(argv), expected_code)
                    self.assertEqual(self._event_lines(legacy_output.getvalue()), [])

                with self.subTest(mode=mode, events_jsonl=True):
                    event_output = io.StringIO()
                    with redirect_stdout(event_output):
                        self.assertEqual(
                            translator.main(argv + ["--events-jsonl"]), expected_code
                        )
                    events = self._event_lines(event_output.getvalue())
                    self.assertTrue(
                        any(event["event"] in {"summary", "error"} for event in events)
                    )


if __name__ == "__main__":
    unittest.main()
