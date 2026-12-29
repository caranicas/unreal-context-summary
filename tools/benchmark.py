"""Generate synthetic fixtures and measure UTF-8 bytes with normalized LF endings."""
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from unreal_context_summary import format_summary, summarize

# name, first diagnostic, repeat count, downstream lines, expected outcome
CASES = [
    ("compile", "Source/A.cpp(8): error C2065: undeclared identifier",
     1, ["BUILD FAILED", "Result: Failed"], "failed"),
    ("cook", "LogCook: Error: Unable to load /Game/Maps/Arena",
     200, ["BUILD FAILED", "AutomationTool exiting with ExitCode=25"], "failed"),
    ("warnings", "LogInit: Warning: Optional setting missing",
     1, ["Result: Succeeded"], "succeeded"),
]
MATCH = re.compile(r"error|warning|fatal|failed|result:|exitcode", re.I)


def size(text):
    return len(text.encode("utf-8"))


def measure(root):
    for name, first, count, tail, status in CASES:
        lines = [f"LogInit: Processing item {i:04d}" for i in range(1000)]
        lines.extend([first] * count + tail)
        log = root / f"{name}.log"
        full = "\n".join(lines) + "\n"
        log.write_bytes(full.encode("utf-8"))
        hits = "".join(f"{i}:{line}\n" for i, line in enumerate(lines, 1) if MATCH.search(line))
        result = summarize(log, 8)
        diagnostic = result["diagnostics"][0]
        if (result["status"], diagnostic["message"], diagnostic["line"],
                diagnostic["occurrences"]) != (status, first, 1001, count):
            raise ValueError(f"Unexpected diagnosis for {name}")
        # Use the same relative filename on every host.
        result["log"] = log.name
        print(name, size(full), size(hits), size(format_summary(result) + "\n"))


if __name__ == "__main__":
    print("case full_bytes matched_bytes summary_bytes")
    with tempfile.TemporaryDirectory() as directory:
        measure(Path(directory))
