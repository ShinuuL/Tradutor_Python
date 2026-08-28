import csv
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

    def test_reserved_event_cannot_be_overwritten(self):
        with self.assertRaises(ValueError):
            CliEventWriter(True, io.StringIO()).emit(
                "summary", **{"event": "forged"}
            )

    def test_emit_flushes_the_event_stream(self):
        class RecordingStream(io.StringIO):
            def __init__(self):
                super().__init__()
                self.flush_calls = 0

            def flush(self):
                self.flush_calls += 1
                super().flush()

        output = RecordingStream()

        CliEventWriter(True, output).emit("summary", outcome="succeeded")

        self.assertEqual(output.flush_calls, 1)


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
                    "encoding": "utf-8",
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

    def _run_translator(self, argv):
        output = io.StringIO()
        with redirect_stdout(output):
            code = translator.main(argv)
        return code, self._event_lines(output.getvalue())

    def _write_failed_report(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(handle, fieldnames=translator.CSV_FIELDS)
            writer.writeheader()
            writer.writerow(
                {
                    "item_id": "T000001",
                    "status": "failed",
                    "file": "story.txt",
                    "line": 1,
                    "source_key": "",
                    "source": "こんにちは",
                    "translated": "",
                    "notes": "falha controlada",
                }
            )

    def _assert_success_contract(self, events, counts, artifacts):
        self.assertTrue(events)
        self.assertTrue(all(event["schemaVersion"] == 1 for event in events))
        self.assertEqual(
            events[-1],
            {
                "schemaVersion": 1,
                "event": "summary",
                "outcome": "succeeded",
                "counts": counts,
            },
        )
        self.assertEqual(
            [event for event in events if event["event"] == "artifact"],
            [
                {
                    "schemaVersion": 1,
                    "event": "artifact",
                    "kind": kind,
                    "path": str(path),
                }
                for kind, path in artifacts
            ],
        )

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
            scanner_events = self._event_lines(event_scanner)
            self.assertEqual(
                [event["event"] for event in scanner_events],
                ["progress", "progress", "artifact", "summary"],
            )
            self.assertTrue(
                all(event["schemaVersion"] == 1 for event in scanner_events)
            )
            self.assertEqual(
                scanner_events[2],
                {
                    "schemaVersion": 1,
                    "event": "artifact",
                    "kind": "scanJsonl",
                    "path": str((work / "scanner-report").with_suffix(".jsonl")),
                },
            )
            self.assertEqual(
                scanner_events[-1],
                {
                    "schemaVersion": 1,
                    "event": "summary",
                    "outcome": "succeeded",
                    "counts": {"entries": 1, "rawEntries": 1},
                },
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

    def test_successful_retry_emits_final_artifacts_and_merged_counts(self):
        with tempfile.TemporaryDirectory() as raw_work:
            work = Path(raw_work)
            _game_root, scan_path, tm_path = self._write_scan(work)
            out_dir = work / "retry-output"
            self._write_failed_report(out_dir / translator.REPORT_CSV)

            code, events = self._run_translator(
                [
                    "retry",
                    "--scan",
                    str(scan_path),
                    "--out-dir",
                    str(out_dir),
                    "--tm",
                    str(tm_path),
                    "--events-jsonl",
                ]
            )

            self.assertEqual(code, 0)
            self._assert_success_contract(
                events,
                {"tm_hit": 1},
                [
                    ("translationCsv", out_dir / translator.REPORT_CSV),
                    ("translationReport", out_dir / translator.REPORT_MD),
                ],
            )
            self.assertTrue((out_dir / translator.REPORT_CSV).is_file())
            self.assertTrue((out_dir / translator.REPORT_MD).is_file())

    def test_no_tokens_pending_emits_needs_review_summary_with_paths(self):
        with tempfile.TemporaryDirectory() as raw_work:
            work = Path(raw_work)
            _game_root, scan_path, _tm_path = self._write_scan(work)
            out_dir = work / "no-tokens-output"

            code, events = self._run_translator(
                [
                    "no-tokens",
                    "--scan",
                    str(scan_path),
                    "--out-dir",
                    str(out_dir),
                    "--engine-name",
                    "test-game",
                    "--events-jsonl",
                ]
            )

            self.assertEqual(code, 1)
            self.assertTrue(all(event["schemaVersion"] == 1 for event in events))
            self.assertEqual(
                events[-1],
                {
                    "schemaVersion": 1,
                    "event": "summary",
                    "outcome": "needs_review",
                    "counts": {"tm_hit": 0, "pending": 1},
                },
            )
            self.assertEqual(
                [event["path"] for event in events if event["event"] == "artifact"],
                [
                    str(out_dir / translator.NO_TOKENS_CSV),
                    str(out_dir / translator.NO_TOKENS_MD),
                ],
            )

    def test_successful_apply_and_restore_emit_manifest_artifacts_and_counts(self):
        with tempfile.TemporaryDirectory() as raw_work:
            work = Path(raw_work)
            game_root = work / "game"
            game_root.mkdir()
            game_file = game_root / "story.txt"
            game_file.write_text("original\n", encoding="utf-8")
            translated_dir = work / "translated"
            translated_dir.mkdir()
            (translated_dir / "story.txt").write_text("translated\n", encoding="utf-8")
            manifest_path = translated_dir / translator.MANIFEST_NAME

            apply_code, apply_events = self._run_translator(
                [
                    "apply",
                    "--translated-dir",
                    str(translated_dir),
                    "--game-root",
                    str(game_root),
                    "--i-approve-write-game-files",
                    "--events-jsonl",
                ]
            )

            self.assertEqual(apply_code, 0)
            self._assert_success_contract(
                apply_events,
                {
                    "applied": 1,
                    "reusedBackups": 0,
                    "protected": 0,
                    "missingOriginal": 0,
                    "failures": 0,
                },
                [("appliedManifest", manifest_path)],
            )
            self.assertTrue(manifest_path.is_file())
            self.assertEqual(game_file.read_text(encoding="utf-8"), "translated\n")

            restore_code, restore_events = self._run_translator(
                ["restore", "--manifest", str(manifest_path), "--events-jsonl"]
            )

            self.assertEqual(restore_code, 0)
            self._assert_success_contract(
                restore_events,
                {"restored": 1, "failures": 0},
                [("restoreManifest", manifest_path)],
            )
            self.assertEqual(game_file.read_text(encoding="utf-8"), "original\n")

    def test_apply_and_restore_errors_include_structured_messages(self):
        with tempfile.TemporaryDirectory() as raw_work:
            work = Path(raw_work)
            apply_code, apply_events = self._run_translator(
                [
                    "apply",
                    "--translated-dir",
                    str(work / "translated"),
                    "--game-root",
                    str(work / "game"),
                    "--events-jsonl",
                ]
            )
            restore_code, restore_events = self._run_translator(
                ["restore", "--manifest", str(work / "missing.json"), "--events-jsonl"]
            )
            _game_root, scan_path, _tm_path = self._write_scan(work)
            retry_dir = work / "retry"
            self._write_failed_report(retry_dir / translator.REPORT_CSV)
            with (retry_dir / translator.REPORT_CSV).open(
                "r", encoding="utf-8-sig", newline=""
            ) as handle:
                rows = list(csv.DictReader(handle))
            rows[0]["item_id"] = "T_DOES_NOT_EXIST"
            with (retry_dir / translator.REPORT_CSV).open(
                "w", encoding="utf-8-sig", newline=""
            ) as handle:
                writer = csv.DictWriter(handle, fieldnames=translator.CSV_FIELDS)
                writer.writeheader()
                writer.writerows(rows)
            retry_code, retry_events = self._run_translator(
                [
                    "retry",
                    "--scan",
                    str(scan_path),
                    "--out-dir",
                    str(retry_dir),
                    "--events-jsonl",
                ]
            )

            self.assertEqual(apply_code, 3)
            self.assertEqual(apply_events[-1]["exitCode"], 3)
            self.assertIn("aprovacao", apply_events[-1]["message"])
            self.assertEqual(restore_code, 2)
            self.assertEqual(restore_events[-1]["exitCode"], 2)
            self.assertIn("manifesto", restore_events[-1]["message"].lower())
            self.assertEqual(retry_code, 2)
            self.assertEqual(retry_events[-1]["exitCode"], 2)
            self.assertIn("nenhum item", retry_events[-1]["message"].lower())


if __name__ == "__main__":
    unittest.main()
