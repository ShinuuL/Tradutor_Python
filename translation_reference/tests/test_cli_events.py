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
    def _project_temporary_directory(self):
        return tempfile.TemporaryDirectory(dir=HERE)

    def test_managed_temporary_directory_stays_inside_the_project(self):
        with self._project_temporary_directory() as raw_work:
            work = Path(raw_work).resolve()
            self.assertTrue(work.is_relative_to(HERE.parent.parent.resolve()))

    def test_sqlite_tm_marks_new_translations_as_llm_origin(self):
        with self._project_temporary_directory() as temp:
            work = Path(temp)
            database = work / "tm.sqlite"
            game = work / "game"
            game.mkdir()
            tm = translator.SQLiteTM(
                database,
                [{"engine": "renpy"}],
                game,
            )

            tm.add_many(
                [
                    {
                        "item_id": "T000001",
                        "file": "story.rpy",
                        "source": "こんにちは",
                        "target": "Hello",
                    }
                ]
            )
            rows = tm._db.lookup(translator.tm_hash_text("こんにちは"))
            tm.close()

            self.assertEqual(rows[0]["status"], "llm")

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
        events = [
            json.loads(line)
            for line in output.splitlines()
            if line.startswith('{"schemaVersion":')
        ]
        for event in events:
            self._assert_v1_event_schema(event)
        return events

    def _run_translator(self, argv):
        output = io.StringIO()
        with redirect_stdout(output):
            code = translator.main(argv)
        return code, self._event_lines(output.getvalue())

    def _run_translator_raw(self, argv):
        output = io.StringIO()
        with redirect_stdout(output):
            code = translator.main(argv)
        return code, output.getvalue()

    def _without_event_lines(self, output):
        return "".join(
            line
            for line in output.splitlines(keepends=True)
            if not line.startswith('{"schemaVersion":')
        )

    def _assert_v1_event_schema(self, event):
        schemas = {
            "progress": {"schemaVersion", "event", "completed", "total"},
            "artifact": {"schemaVersion", "event", "kind", "path"},
            "summary": {"schemaVersion", "event", "outcome", "counts"},
            "error": {"schemaVersion", "event", "message", "exitCode"},
            "log": {"schemaVersion", "event", "message", "level"},
        }
        self.assertEqual(event.get("schemaVersion"), 1)
        self.assertIn(event.get("event"), schemas)
        self.assertEqual(set(event), schemas[event["event"]])
        if event["event"] == "progress":
            self.assertIsInstance(event["completed"], int)
            self.assertIsInstance(event["total"], int)
            self.assertGreaterEqual(event["completed"], 0)
            self.assertGreater(event["total"], 0)
            self.assertLessEqual(event["completed"], event["total"])
        elif event["event"] == "artifact":
            self.assertIsInstance(event["kind"], str)
            self.assertTrue(event["kind"])
            self.assertIsInstance(event["path"], str)
            self.assertTrue(event["path"])
        elif event["event"] == "summary":
            self.assertIn(
                event["outcome"],
                {"succeeded", "needs_review", "failed", "cancelled"},
            )
            self.assertIsInstance(event["counts"], dict)
            self.assertTrue(
                all(
                    isinstance(key, str)
                    and isinstance(value, int)
                    and value >= 0
                    for key, value in event["counts"].items()
                )
            )
        elif event["event"] == "error":
            self.assertIsInstance(event["message"], str)
            self.assertTrue(event["message"])
            self.assertIsInstance(event["exitCode"], int)
        else:
            self.assertIsInstance(event["message"], str)
            self.assertIn(event["level"], {"info", "warning", "error"})

    def test_events_jsonl_preserves_legacy_stdout_and_exit_codes_for_every_mode(self):
        with self._project_temporary_directory() as raw_work:
            work = Path(raw_work)
            game_root, scan_path, tm_path = self._write_scan(work)
            scanner_args = [
                str(game_root),
                "--out",
                str(work / "scanner-report"),
            ]
            legacy_scanner = self._run_scanner(scanner_args)
            event_scanner = self._run_scanner(scanner_args + ["--events-jsonl"])
            self.assertEqual(
                self._without_event_lines(event_scanner), legacy_scanner
            )
            self.assertTrue(self._event_lines(event_scanner))

            modes = [
                [
                    str(scan_path),
                    "--out-dir",
                    str(work / "translate"),
                    "--tm",
                    str(tm_path),
                    "--dry-run",
                ],
                [
                    "retry",
                    "--scan",
                    str(scan_path),
                    "--out-dir",
                    str(work / "missing-retry"),
                ],
                [
                    "no-tokens",
                    "--scan",
                    str(scan_path),
                    "--out-dir",
                    str(work / "no-tokens"),
                    "--engine-name",
                    "fixture",
                ],
                [
                    "low-cost",
                    "--scan",
                    str(scan_path),
                    "--out-dir",
                    str(work / "low-cost"),
                    "--tm",
                    str(tm_path),
                ],
                [
                    "apply",
                    "--translated-dir",
                    str(work / "missing-translated"),
                    "--game-root",
                    str(game_root),
                ],
                [
                    "restore",
                    "--manifest",
                    str(work / "missing-manifest.json"),
                ],
            ]

            for argv in modes:
                with self.subTest(mode=argv[0]):
                    legacy_code, legacy_stdout = self._run_translator_raw(argv)
                    event_code, event_stdout = self._run_translator_raw(
                        argv + ["--events-jsonl"]
                    )
                    events = self._event_lines(event_stdout)

                    self.assertEqual(event_code, legacy_code)
                    self.assertEqual(
                        self._without_event_lines(event_stdout), legacy_stdout
                    )
                    self.assertTrue(events)

    def test_empty_scanner_omits_progress_and_keeps_a_valid_v1_summary(self):
        with self._project_temporary_directory() as raw_work:
            work = Path(raw_work)
            empty_game = work / "empty-game"
            empty_game.mkdir()
            output = self._run_scanner(
                [
                    str(empty_game),
                    "--out",
                    str(work / "empty-report"),
                    "--events-jsonl",
                ]
            )

            events = self._event_lines(output)
            self.assertEqual(
                [event["event"] for event in events],
                ["artifact", "summary"],
            )
            self.assertEqual(events[-1]["outcome"], "succeeded")
            self.assertEqual(events[-1]["counts"], {"entries": 0, "rawEntries": 0})

    def test_successful_apply_and_restore_preserve_legacy_stdout_and_exit_codes(self):
        with self._project_temporary_directory() as raw_work:
            work = Path(raw_work)
            results = {}
            for events_jsonl in (False, True):
                label = "events" if events_jsonl else "legacy"
                fixture = work / label
                game_root = fixture / "game"
                translated_dir = fixture / "translated"
                game_root.mkdir(parents=True)
                translated_dir.mkdir(parents=True)
                (game_root / "story.txt").write_text("original\n", encoding="utf-8")
                (translated_dir / "story.txt").write_text(
                    "translated\n", encoding="utf-8"
                )
                apply_args = [
                    "apply",
                    "--translated-dir",
                    str(translated_dir),
                    "--game-root",
                    str(game_root),
                    "--i-approve-write-game-files",
                ]
                if events_jsonl:
                    apply_args.append("--events-jsonl")
                apply_code, apply_stdout = self._run_translator_raw(apply_args)

                manifest = translated_dir / translator.MANIFEST_NAME
                restore_args = ["restore", "--manifest", str(manifest)]
                if events_jsonl:
                    restore_args.append("--events-jsonl")
                restore_code, restore_stdout = self._run_translator_raw(restore_args)
                results[label] = {
                    "root": str(fixture),
                    "applyCode": apply_code,
                    "applyStdout": apply_stdout,
                    "restoreCode": restore_code,
                    "restoreStdout": restore_stdout,
                }

            self.assertEqual(results["legacy"]["applyCode"], 0)
            self.assertEqual(results["events"]["applyCode"], 0)
            self.assertEqual(results["legacy"]["restoreCode"], 0)
            self.assertEqual(results["events"]["restoreCode"], 0)
            self.assertEqual(
                results["legacy"]["applyStdout"].replace(
                    results["legacy"]["root"], "<fixture>"
                ),
                self._without_event_lines(results["events"]["applyStdout"]).replace(
                    results["events"]["root"], "<fixture>"
                ),
            )
            self.assertEqual(
                results["legacy"]["restoreStdout"].replace(
                    results["legacy"]["root"], "<fixture>"
                ),
                self._without_event_lines(results["events"]["restoreStdout"]).replace(
                    results["events"]["root"], "<fixture>"
                ),
            )
            self.assertTrue(self._event_lines(results["events"]["applyStdout"]))
            self.assertTrue(self._event_lines(results["events"]["restoreStdout"]))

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

    def _assert_success_contract(self, events, counts, artifacts, progress_total=None):
        self.assertTrue(events)
        self.assertTrue(all(event["schemaVersion"] == 1 for event in events))
        expected_events = ["artifact"] * len(artifacts) + ["summary"]
        if progress_total is not None:
            expected_events = ["progress", "progress"] + expected_events
            self.assertEqual(
                events[:2],
                [
                    {
                        "schemaVersion": 1,
                        "event": "progress",
                        "completed": 0,
                        "total": progress_total,
                    },
                    {
                        "schemaVersion": 1,
                        "event": "progress",
                        "completed": progress_total,
                        "total": progress_total,
                    },
                ],
            )
        self.assertEqual([event["event"] for event in events], expected_events)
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

    def _assert_error_contract(self, events, exit_code, message_fragment):
        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertEqual(event["schemaVersion"], 1)
        self.assertEqual(event["event"], "error")
        self.assertEqual(event["exitCode"], exit_code)
        self.assertIn(message_fragment, event["message"].lower())

    def test_events_flag_is_opt_in_for_scanner_and_legacy_translator_modes(self):
        with self._project_temporary_directory() as raw_work:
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
            self.assertEqual(
                scanner_events[:2],
                [
                    {
                        "schemaVersion": 1,
                        "event": "progress",
                        "completed": 0,
                        "total": 1,
                    },
                    {
                        "schemaVersion": 1,
                        "event": "progress",
                        "completed": 1,
                        "total": 1,
                    },
                ],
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

    def test_successful_translation_emits_complete_jsonl_contract(self):
        with self._project_temporary_directory() as raw_work:
            work = Path(raw_work)
            _game_root, scan_path, tm_path = self._write_scan(work)
            out_dir = work / "translated-output"

            code, events = self._run_translator(
                [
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
                progress_total=1,
            )
            self.assertTrue((out_dir / translator.REPORT_CSV).is_file())
            self.assertTrue((out_dir / translator.REPORT_MD).is_file())

    def test_successful_low_cost_emits_complete_jsonl_contract(self):
        with self._project_temporary_directory() as raw_work:
            work = Path(raw_work)
            _game_root, scan_path, tm_path = self._write_scan(work)
            out_dir = work / "low-cost-output"

            code, events = self._run_translator(
                [
                    "low-cost",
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
                    ("lowCostCsv", out_dir / translator.LOW_COST_CSV),
                    ("lowCostReport", out_dir / translator.LOW_COST_MD),
                ],
                progress_total=1,
            )
            self.assertTrue((out_dir / translator.LOW_COST_CSV).is_file())
            self.assertTrue((out_dir / translator.LOW_COST_MD).is_file())

    def test_successful_retry_emits_final_artifacts_and_merged_counts(self):
        with self._project_temporary_directory() as raw_work:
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
                progress_total=1,
            )
            self.assertTrue((out_dir / translator.REPORT_CSV).is_file())
            self.assertTrue((out_dir / translator.REPORT_MD).is_file())

    def test_no_tokens_pending_emits_needs_review_summary_with_paths(self):
        with self._project_temporary_directory() as raw_work:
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
            self.assertEqual(
                [event["event"] for event in events],
                ["progress", "progress", "artifact", "artifact", "summary"],
            )
            self.assertTrue(all(event["schemaVersion"] == 1 for event in events))
            self.assertEqual(
                events[:2],
                [
                    {
                        "schemaVersion": 1,
                        "event": "progress",
                        "completed": 0,
                        "total": 1,
                    },
                    {
                        "schemaVersion": 1,
                        "event": "progress",
                        "completed": 1,
                        "total": 1,
                    },
                ],
            )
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
                [
                    (event["kind"], event["path"])
                    for event in events
                    if event["event"] == "artifact"
                ],
                [
                    ("noTokensCsv", str(out_dir / translator.NO_TOKENS_CSV)),
                    ("pendingReport", str(out_dir / translator.NO_TOKENS_MD)),
                ],
            )
            self.assertTrue((out_dir / translator.NO_TOKENS_CSV).is_file())
            self.assertTrue((out_dir / translator.NO_TOKENS_MD).is_file())

    def test_no_tokens_uses_only_the_explicit_managed_sqlite_path(self):
        with self._project_temporary_directory() as raw_work:
            work = Path(raw_work)
            _game_root, scan_path, _tm_path = self._write_scan(work)
            managed_tm = work / "app-data" / "translation-memory"
            managed_tm.mkdir(parents=True)
            (managed_tm / "global.jsonl").write_text(
                json.dumps({"source": "こんにちは", "target": "Hello"}) + "\n",
                encoding="utf-8",
            )
            sqlite_path = managed_tm / "tm.sqlite"

            code, events = self._run_translator(
                [
                    "no-tokens",
                    "--scan",
                    str(scan_path),
                    "--out-dir",
                    str(work / "no-tokens-from-sqlite"),
                    "--engine-name",
                    "test-game",
                    "--tm-db",
                    str(sqlite_path),
                    "--events-jsonl",
                ]
            )

            self.assertEqual(code, 0)
            self.assertTrue(sqlite_path.is_file())
            self.assertEqual(events[-1]["counts"], {"tm_hit": 1, "pending": 0})

    def test_successful_apply_and_restore_emit_manifest_artifacts_and_counts(self):
        with self._project_temporary_directory() as raw_work:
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

    def test_failed_apply_emits_the_recovery_manifest_before_the_first_game_write(self):
        with self._project_temporary_directory() as raw_work:
            work = Path(raw_work)
            game_root = work / "game"
            game_root.mkdir()
            game_file = game_root / "story.txt"
            game_file.write_text("original\n", encoding="utf-8")
            translated_dir = work / "translated"
            translated_dir.mkdir()
            (translated_dir / "story.txt").write_text("translated\n", encoding="utf-8")
            manifest_path = translated_dir / translator.MANIFEST_NAME
            output = io.StringIO()
            artifact_seen_before_write = False
            real_write_bytes = Path.write_bytes

            def fail_first_game_write(path, data):
                nonlocal artifact_seen_before_write
                if Path(path) == game_file:
                    artifact_seen_before_write = any(
                        event["event"] == "artifact"
                        and event["kind"] == "appliedManifest"
                        for event in self._event_lines(output.getvalue())
                    )
                    raise OSError("controlled game write failure")
                return real_write_bytes(path, data)

            with mock.patch.object(Path, "write_bytes", new=fail_first_game_write):
                with redirect_stdout(output):
                    code = translator.main(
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

            events = self._event_lines(output.getvalue())
            self.assertEqual(code, 2)
            self.assertTrue(manifest_path.is_file())
            self.assertTrue((game_root / "story.txt.bak").is_file())
            self.assertTrue(artifact_seen_before_write)
            self.assertEqual(
                [event["event"] for event in events],
                ["artifact", "error"],
            )
            self.assertEqual(events[0]["path"], str(manifest_path))

    def test_apply_and_restore_errors_include_structured_messages(self):
        with self._project_temporary_directory() as raw_work:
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
            self._assert_error_contract(apply_events, 3, "aprovacao")
            self.assertEqual(restore_code, 2)
            self._assert_error_contract(restore_events, 2, "manifesto")
            self.assertEqual(retry_code, 2)
            self._assert_error_contract(retry_events, 2, "nenhum item")


if __name__ == "__main__":
    unittest.main()
