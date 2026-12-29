"""Exercise the installed CLI outside the checkout with synthetic Unreal logs."""
import json
import os
from importlib.metadata import version
from pathlib import Path
import subprocess
import sys
import tempfile


def check_install():
    with tempfile.TemporaryDirectory() as folder:
        def run(*args, expected=0):
            process = subprocess.run(args, cwd=folder, capture_output=True, text=True)
            if process.returncode != expected:
                raise RuntimeError(f"{args} returned {process.returncode}: {process.stderr}")
            return process.stdout.strip()

        cli = "unreal-context-summary"
        installed = version(cli)
        expected = os.environ.get("RELEASE_VERSION")
        if expected and installed != expected:
            raise AssertionError(f"Expected {expected}, installed {installed}")
        if run(cli, "--version") != f"{cli} {installed}":
            raise AssertionError("CLI and package versions differ")
        log = Path(folder) / "Example Project.log"
        for message, status, severity in [
            ("Source/Main.cpp(8): error C2065: undefined identifier", "failed", "error"),
            ("LogCook: Error: Missing /Game/Arena", "failed", "error"),
            ("LogInit: Warning: Optional setting missing", "succeeded", "warning"),
        ]:
            footer = "Result: Succeeded" if status == "succeeded" else "Result: Failed"
            log.write_text(f"LogInit: Starting\n{message}\n{message}\n{footer}\n", encoding="utf-8")
            result = json.loads(run(cli, log.name, "--no-stats", "--format", "json"))
            assert result["status"] == status, result
            diagnostic, = result["diagnostics"]
            assert diagnostic["severity"] == severity and diagnostic["line"] == 2, result
            assert diagnostic["occurrences"] == 2, result
        assert "SUCCEEDED" in run(sys.executable, "-I", "-m", "unreal_context_summary", log.name, "--no-stats")
        run(cli, "missing.log", "--no-stats", expected=2)
        print(f"Installed {cli} {installed} passed")


if __name__ == "__main__":
    check_install()
