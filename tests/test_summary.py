import contextlib
from datetime import date, datetime, timezone
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from unreal_context_summary import (
    NO_STATS_ENV,
    STATS_PATH_ENV,
    build_usage_record,
    default_stats_path,
    estimate_tokens,
    format_stats,
    load_stats,
    main,
    record_usage,
    summarize,
)


class SummaryTests(unittest.TestCase):
    def summarize_log(self, contents, *, encoding="utf-8", limit=8):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "Log.txt"
            log.write_text(contents, encoding=encoding)
            return summarize(log, limit)

    def test_failed_cook_prioritizes_errors_and_groups_repeats(self):
        result = self.summarize_log(
            "********** COOK COMMAND STARTED **********\n"
            "LogCook: Warning: Slow save\n"
            "UATHelper: Packaging (Windows): LogCook: Error: Missing /Game/Arena\n"
            "UATHelper: Packaging (Windows): LogCook: Error: Missing /Game/Arena\n"
            "AutomationTool exiting with ExitCode=25 (Error_UnknownCookFailure)\n",
            limit=1,
        )
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["last_stage"], "cook")
        self.assertEqual(result["automation_tool_exit_code"], 25)
        self.assertEqual(result["counts"], {"fatal": 0, "error": 2, "warning": 1})
        self.assertEqual(result["diagnostics"][0]["line"], 3)
        self.assertEqual(result["diagnostics"][0]["occurrences"], 2)
        self.assertEqual(result["omitted_diagnostics"], 1)

    def test_crash_in_utf16_preserves_stack_and_cannot_report_success(self):
        contents = (
            "[2026.12.20-01.02.03:100][  0]LogWindows: Error: Assertion failed: State\n"
            "LogWindows: Error: [Callstack] UnrealEditor-Game.dll!StartGame()\n"
            "AutomationTool exiting with ExitCode=0 (Success)\n"
        )
        result = self.summarize_log(contents, encoding="utf-16")
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["counts"], {"fatal": 1, "error": 0, "warning": 0})
        self.assertIn("StartGame()", result["callstack_excerpt"][0])
        self.assertEqual(result["input_bytes"], len(contents.encode("utf-8")))

    def test_editor_activity_without_completion_is_unknown(self):
        self.assertEqual(self.summarize_log("LogWorld: Display: Loaded Map\n")["status"], "unknown")

    def test_ubt_completion_and_msvc_diagnostic(self):
        self.assertEqual(self.summarize_log("Result: Succeeded\n")["status"], "succeeded")
        result = self.summarize_log("Game.cpp(52): error C2065: 'State': undeclared identifier\n")
        self.assertEqual(result["status"], "failed")
        self.assertIn("Game.cpp(52)", result["diagnostics"][0]["message"])


class StatsTests(unittest.TestCase):
    def test_cli_records_usage_and_reports_json_and_daily_stats(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            log = root / "Cook.log"
            stats_file = root / "usage.jsonl"
            filler = "LogWorld: Display: Streaming sublevel chunk\n" * 200
            log.write_text(
                filler + "LogCook: Error: Missing /Game/Maps/TestMap\nAutomationTool exiting with ExitCode=25\n",
                encoding="utf-8",
            )
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main([str(log), "--stats-file", str(stats_file)])
            self.assertEqual(code, 0)
            self.assertIn("FAILED | AutomationTool exit: 25", out.getvalue())
            self.assertTrue(stats_file.is_file())

            raw_ledger = stats_file.read_text(encoding="utf-8")
            self.assertNotIn("Cook.log", raw_ledger)
            self.assertNotIn("TestMap", raw_ledger)

            stats_out = io.StringIO()
            with contextlib.redirect_stdout(stats_out):
                code = main(["--stats", "--format", "json", "--stats-file", str(stats_file)])
            self.assertEqual(code, 0)
            payload = json.loads(stats_out.getvalue())
            self.assertEqual(payload["summary"]["runs"], 1)
            self.assertGreater(payload["summary"]["saved_bytes"], 5000)
            self.assertGreater(payload["summary"]["saved_tokens_est"], 1000)
            self.assertGreater(payload["summary"]["savings_pct"], 90.0)
            self.assertEqual(len(payload["daily"]), 1)

            text_out = io.StringIO()
            with contextlib.redirect_stdout(text_out):
                code = main(["--stats", "--daily", "--stats-file", str(stats_file)])
            self.assertEqual(code, 0)
            self.assertIn("estimated tokens saved", text_out.getvalue())
            self.assertIn(payload["daily"][0]["date"], text_out.getvalue())

    def test_json_format_summarization_and_env_stats_file_override(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            log = root / "Build.log"
            stats_file = root / "env_usage.jsonl"
            log.write_text(("LogTemp: Display: Step\n" * 40) + "Result: Succeeded\n", encoding="utf-8")

            with patch.dict(os.environ, {STATS_PATH_ENV: str(stats_file)}):
                self.assertEqual(default_stats_path(), stats_file)
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    self.assertEqual(main([str(log), "--format", "json"]), 0)
                parsed = json.loads(out.getvalue())
                self.assertEqual(parsed["status"], "succeeded")
                record = json.loads(stats_file.read_text(encoding="utf-8").strip())
                self.assertEqual(record["format"], "json")
                self.assertEqual(record["output_bytes"], len(out.getvalue().encode("utf-8")))

    def test_no_stats_flag_and_env_skip_recording(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            log = root / "Build.log"
            stats_file = root / "usage.jsonl"
            log.write_text("Result: Succeeded\n", encoding="utf-8")

            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main([str(log), "--no-stats", "--stats-file", str(stats_file)]), 0)
            self.assertFalse(stats_file.exists())

            with patch.dict(os.environ, {NO_STATS_ENV: "1", STATS_PATH_ENV: str(stats_file)}):
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(main([str(log)]), 0)
            self.assertFalse(stats_file.exists())

    def test_best_effort_recording_survives_unwritable_path_and_missing_home(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            log = root / "Build.log"
            log.write_text("Result: Succeeded\n", encoding="utf-8")

            # Existing directory as stats file fails to open for append, but summarization still succeeds.
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(main([str(log), "--stats-file", str(root)]), 0)
            self.assertIn("SUCCEEDED", out.getvalue())

            # Unix can still resolve a home via the account database without HOME.
            with patch.dict(os.environ, {}, clear=True), patch.object(
                Path, "home", side_effect=RuntimeError("Home unavailable")
            ):
                out2 = io.StringIO()
                with contextlib.redirect_stdout(out2):
                    self.assertEqual(main([str(log)]), 0)
                self.assertIn("SUCCEEDED", out2.getvalue())

                # --stats should exit cleanly with status 2 instead of a traceback.
                with contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as ctx:
                        main(["--stats"])
                    self.assertEqual(ctx.exception.code, 2)

            # --stats with a directory path exits cleanly with status 2.
            with contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as ctx:
                    main(["--stats", "--stats-file", str(root)])
                self.assertEqual(ctx.exception.code, 2)

    def test_load_stats_filters_days_boundary_and_handles_corrupt_records(self):
        with tempfile.TemporaryDirectory() as folder:
            stats_file = Path(folder) / "usage.jsonl"
            sample = {"status": "succeeded", "lines_read": 100, "input_bytes": 4000}
            just_outside = build_usage_record(sample, "short", "text", now=datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc))
            on_boundary = build_usage_record(sample, "short", "text", now=datetime(2026, 12, 16, 9, 0, tzinfo=timezone.utc))
            recent = build_usage_record(sample, "short", "text", now=datetime(2026, 12, 22, 9, 0, tzinfo=timezone.utc))
            record_usage(just_outside, stats_file)
            record_usage(on_boundary, stats_file)
            record_usage(recent, stats_file)

            with stats_file.open("a", encoding="utf-8") as handle:
                handle.write("not valid json\n")
                handle.write("[]\n")
                handle.write('{"date": "2026-12-22", "input_bytes": Infinity, "output_bytes": 0}\n')
                handle.write('{"date": "2026-12-22", "input_bytes": true, "output_bytes": false}\n')
                handle.write('{"date": "2026-12-22", "input_bytes": -5, "output_bytes": 0}\n')
                # Valid ts-only fallback and clamped saved_bytes > input_bytes
                handle.write('{"ts": "2026-12-21T10:00:00+00:00", "input_bytes": 100, "output_bytes": 20, "saved_bytes": 999}\n')

            stats = load_stats(stats_file, days=7, today=date(2026, 12, 22))
            self.assertEqual([row["date"] for row in stats["daily"]], ["2026-12-16", "2026-12-21", "2026-12-22"])
            self.assertEqual(stats["skipped_records"], 5)
            day_21 = next(row for row in stats["daily"] if row["date"] == "2026-12-21")
            self.assertEqual(day_21["saved_bytes"], 100)
            self.assertEqual(day_21["savings_pct"], 100.0)
            self.assertIn("Skipped unreadable records: 5", format_stats(stats, show_daily=True))

            # Large days does not overflow date.min.
            all_stats = load_stats(stats_file, days=1_000_000, today=date(2026, 12, 22))
            self.assertEqual(all_stats["summary"]["runs"], 4)

            with self.assertRaises(ValueError):
                load_stats(stats_file, days=0)

    def test_empty_stats_cli_and_tiny_log_clamp_savings_at_zero(self):
        with tempfile.TemporaryDirectory() as folder:
            missing = Path(folder) / "missing.jsonl"
            text_out = io.StringIO()
            with contextlib.redirect_stdout(text_out):
                self.assertEqual(main(["--stats", "--daily", "--stats-file", str(missing)]), 0)
            self.assertIn("No daily usage recorded.", text_out.getvalue())

            json_out = io.StringIO()
            with contextlib.redirect_stdout(json_out):
                self.assertEqual(main(["--stats", "--format", "json", "--stats-file", str(missing)]), 0)
            payload = json.loads(json_out.getvalue())
            self.assertEqual(payload["summary"]["runs"], 0)
            self.assertEqual(payload["daily"], [])

            record = build_usage_record(
                {"status": "unknown", "lines_read": 1, "input_bytes": 10},
                "a much longer output string than the tiny input",
                "json",
            )
            self.assertEqual(record["saved_bytes"], 0)
            self.assertEqual(record["saved_tokens_est"], 0)
            self.assertEqual(estimate_tokens(400), 100)

    def test_invalid_cli_flag_combinations_exit_nonzero(self):
        for argv in ([], ["--daily"], ["--days", "7"], ["--stats", "Log.txt"], ["--stats", "--days", "0"]):
            with self.subTest(argv=argv), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as ctx:
                    main(argv)
                self.assertEqual(ctx.exception.code, 2)
