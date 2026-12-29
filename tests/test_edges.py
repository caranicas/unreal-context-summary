import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import unreal_context_summary as ucs


class EdgeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.log = self.root / "Example.log"

    def test_fatal_priority_and_stack_limit(self):
        self.log.write_text("LogInit: Warning: slow\nBUILD FAILED\nFatal error: crash\n"
                            + "".join(f"[Callstack] Frame{i}\n" for i in [1, 1, 2, 3, 4]))
        result = ucs.summarize(self.log, 1)
        self.assertEqual(result["counts"], {"warning": 1, "error": 1, "fatal": 1})
        self.assertEqual(result["diagnostics"][0]["line"], 3)
        self.assertEqual(result["omitted_diagnostics"], 2)
        with contextlib.redirect_stdout(io.StringIO()) as text:
            ucs.print_summary(result)
        self.assertIn("Call stack excerpt", text.getvalue())
        self.assertEqual(text.getvalue().count("[Callstack]"), 3)
        self.assertNotIn("Frame4", text.getvalue())

    def test_stage_boundaries_bom_and_invalid_input(self):
        self.log.write_bytes(b"\xef\xbb\xbf*** BUILD COMMAND STARTED ***\r\n"
                             b"\x1b[31mLogInit: Error: same\x1b[0m\r\n"
                             b"*** COOK COMMAND STARTED ***\nLogInit: Error: same\n\xff")
        result = ucs.summarize(self.log, 2)
        self.assertEqual([(d["stage"], d["line"]) for d in result["diagnostics"]],
                         [("build", 2), ("cook", 4)])
        self.assertIn("last stage: cook", ucs.format_summary(result))
        self.assertEqual(ucs.summarize(self.log, 0)["omitted_diagnostics"], 2)

    def test_bad_arguments_and_missing_log(self):
        for args in [["--limit", "-1"], ["--days", "3", "example"], ["--daily", "example"],
                     [str(self.log)]]:
            with self.subTest(args=args), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ex:
                ucs.main(args)
            self.assertEqual(ex.exception.code, 2)

    def test_ledger_must_never_change_the_log(self):
        self.log.write_bytes(b"Result: Succeeded\n")
        alias = self.root / "usage.jsonl"
        os.link(self.log, alias)
        for path in (self.log, alias):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(ucs.main([str(self.log), "--stats-file", str(path)]), 0)
            self.assertEqual(self.log.read_bytes(), b"Result: Succeeded\n")

    def test_platform_stats_locations(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(Path, "home", return_value=self.root):
            self.assertTrue(ucs.default_stats_path().is_relative_to(self.root))
            data = self.root / "data"
            with patch.dict(os.environ, {"LOCALAPPDATA": str(data), "XDG_STATE_HOME": str(data)}):
                self.assertEqual(ucs.default_stats_path(), data / "unreal-context-summary/usage.jsonl")

    def test_legacy_ledger_and_blank_lines(self):
        row = {"ts": "2026-01-01T00:00:00", "input_bytes": 10, "output_bytes": 4, "lines_read": 2}
        self.log.write_text("\n{}\n" + json.dumps(row) + "\n" + json.dumps(dict(row, date=False)))
        stats = ucs.load_stats(self.log)
        self.assertEqual(stats["skipped_records"], 2)
        self.assertEqual(stats["summary"]["runs"], 1)
        self.assertIn("Skipped unreadable records: 2", ucs.format_stats(stats))

    def test_missing_file_at_process_boundary(self):
        script = Path(ucs.__file__).resolve()
        result = subprocess.run([sys.executable, script, self.log], capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertNotIn(b"Traceback", result.stderr)
        self.assertEqual(result.stdout, b"")
