import tempfile
import unittest
from pathlib import Path

from unreal_context_summary import summarize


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
        result = self.summarize_log(
            "[2026.12.20-01.02.03:100][  0]LogWindows: Error: Assertion failed: State\n"
            "LogWindows: Error: [Callstack] UnrealEditor-Game.dll!StartGame()\n"
            "AutomationTool exiting with ExitCode=0 (Success)\n",
            encoding="utf-16",
        )
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["counts"], {"fatal": 1, "error": 0, "warning": 0})
        self.assertIn("StartGame()", result["callstack_excerpt"][0])

    def test_editor_activity_without_completion_is_unknown(self):
        self.assertEqual(self.summarize_log("LogWorld: Display: Loaded Map\n")["status"], "unknown")

    def test_ubt_completion_and_msvc_diagnostic(self):
        self.assertEqual(self.summarize_log("Result: Succeeded\n")["status"], "succeeded")
        result = self.summarize_log("Game.cpp(52): error C2065: 'State': undeclared identifier\n")
        self.assertEqual(result["status"], "failed")
        self.assertIn("Game.cpp(52)", result["diagnostics"][0]["message"])
