import unittest
from pathlib import Path
from unittest.mock import patch

import unreal_context_summary as cli


PASS = "LogAutomationController: Display: Test Completed. Result={Success} Name={Sample}"
QUEUE = "LogAutomationCommandLine: Display: ...Automation Test Queue Empty 1 test performed."
EXIT = "LogWindows: FPlatformMisc::RequestExitWithStatus(1, 0, FEngineLoop::Tick.GScopedTestExit)"


def parse(*lines, limit=8):
    with patch.object(cli, "read_log", return_value=[line + "\n" for line in lines]):
        return cli.summarize(Path("Example.log"), limit)


class EvidenceTests(unittest.TestCase):
    def test_wrapped_crash_does_not_capture_unrelated_entries(self):
        for header, following in [
            ("a.cpp: fatal error C1083: missing", "Building Sample.cpp"),
            ("Sample.cpp:3:10: fatal error: missing", "Building Sample.cpp"),
            ("Fatal error: crash", "UATHelper: Packaging (Windows): RunUAT: LogInit: Starting"),
        ]:
            self.assertNotIn("detail", parse(header, following)["diagnostics"][0])
        r = parse("[123]LogWindows: Error: appError called: Fatal error: crash", "Invalid package")
        self.assertEqual(r["diagnostics"][0]["detail"]["line"], 2)
        for wrapper in ("RunUAT: ", "UATHelper: Packaging (Windows): ", "\x1b[31m"):
            with self.subTest(wrapper=wrapper):
                header = wrapper + "Fatal error: crash"
                for line in ("LogInit: Starting", "[123] Next entry"):
                    r = parse(header, wrapper + line)
                    self.assertNotIn("detail", r["diagnostics"][0])
                r = parse(header, wrapper + "Invalid package name")
                self.assertEqual(r["diagnostics"][0]["detail"]["message"], "Invalid package name")

    def test_crash_reason_retains_own_line_and_bound(self):
        for header in ("Fatal error: [File:Store.cpp]", "Assertion failed: Offset < Size"):
            r = parse(header, "Invalid offset " + "x" * 600, "Next message", limit=1)
            detail = r["diagnostics"][0]["detail"]
            self.assertEqual(detail["line"], 2)
            self.assertEqual(len(detail["message"]), 500)
            self.assertIn("line 2 | Invalid offset", cli.format_summary(r))
            self.assertEqual(r["counts"]["fatal"], 1)

    def test_no_spurious_detail_or_suppressed_diagnostic(self):
        for line in ("", "LogInit: Starting", "[Callstack] Frame", "LogCook: Error: Missing",
                     "Result: Failed", "AutomationTool exiting with ExitCode=25", "*** COOK COMMAND STARTED ***"):
            r = parse("Fatal error: crash", line, "Later")
            self.assertNotIn("detail", r["diagnostics"][0])
        self.assertEqual(parse("Fatal error: crash", "Error: Second")["counts"]["error"], 1)
        self.assertNotIn("reason", cli.format_summary(parse("Fatal error: crash", "reason", limit=0)))

    def test_first_assertion_precedes_failure_wrapper(self):
        r = parse("LogAutomationController: Error: Test Completed. Result={Fail} Name={Sample}",
                  "LogAutomationController: Error: Expected a value", QUEUE, EXIT, limit=1)
        self.assertEqual(r["diagnostics"][0]["line"], 2)
        self.assertEqual(r["status"], "failed")
        self.assertEqual(r["automation"]["failed"], 1)
        self.assertEqual(r["omitted_diagnostics"], 1)

    def test_success_needs_complete_evidence(self):
        for lines in [(QUEUE, EXIT), (PASS, QUEUE), (PASS, EXIT), (EXIT,), (EXIT, PASS, QUEUE),
                      (PASS, PASS, QUEUE, EXIT), (QUEUE.replace("1 test", "0 tests"), EXIT)]:
            self.assertEqual(parse(*lines)["status"], "unknown")
        r = parse("LogInit: Warning: Optional", PASS, QUEUE, EXIT)
        self.assertEqual(r["status"], "succeeded")
        self.assertEqual(r["automation"]["passed"], 1)
        self.assertIn("line 3", cli.format_summary(r))
        self.assertIn("exit 0 at line 4", cli.format_summary(r))

    def test_failures_override_clean_exit(self):
        for failure in ("LogInit: Error: Missing", PASS.replace("Success", "Fail"),
                        "LogAutomationCommandLine: Display: **** TEST COMPLETE. EXIT CODE: -1 ****"):
            self.assertEqual(parse(failure, PASS, QUEUE, EXIT)["status"], "failed")
        self.assertEqual(parse(PASS, QUEUE, EXIT.replace("1, 0", "1, 1"))["status"], "failed")

    def test_uncertain_and_incomplete_results(self):
        skipped = PASS.replace("Success", "Skipped")
        r = parse(skipped, PASS, QUEUE, EXIT)
        self.assertEqual(r["status"], "unknown")
        self.assertIn("1 other", cli.format_summary(r))
        self.assertNotIn("performed", cli.format_summary(parse(PASS)))
        self.assertNotIn("exit 0", cli.format_summary(parse(PASS, QUEUE)))
        self.assertEqual(parse(PASS, QUEUE, PASS, EXIT)["status"], "unknown")
        self.assertIsNone(parse("LogInit: Started")["automation"])

    def test_explicit_nonzero_test_exit_survives_engine_shutdown(self):
        r = parse(PASS, QUEUE, "LogAutomationCommandLine: Display: TEST COMPLETE. EXIT CODE: 3", EXIT)
        self.assertEqual(r["status"], "failed")
        self.assertEqual(r["automation"]["exit_code"], 3)
        self.assertEqual(r["automation"]["exit_line"], 3)
