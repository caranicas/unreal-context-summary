"""Read Unreal logs and report the diagnostics a developer needs first."""

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
import io
import json
from pathlib import Path
import re


ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
PREFIX = re.compile(r"^(?:\[[^\]]+\]\s*)+|^(?:UATHelper|RunUAT):\s+(?:(?:Packaging|Cooking|Building|Deploying)(?: \([^)]*\))?:\s+)?", re.I)
EXIT = re.compile(r"\bAutomationTool exiting with ExitCode\s*=\s*(-?\d+)", re.I)
BUILD_RESULT = re.compile(r"^Result:\s*(Succeeded|Failed\b.*)", re.I)
STAGE = re.compile(r"\*{3,}\s*(BUILD|COOK|STAGE|PACKAGE|DEPLOY|ARCHIVE) COMMAND STARTED", re.I)
DIAGNOSTIC = re.compile(r"\b(fatal error|error|warning):\s*(.+)$", re.I)
COMPILER = re.compile(r"\b(fatal error|error|warning)\s+([A-Z]+\d+):\s*(.+)$", re.I)
ASSERTION = re.compile(r"(?:Assertion failed:|Fatal error:|Unhandled Exception:|LowLevelFatalError)", re.I)
STACK = re.compile(r"\[Callstack\]|\bUnknownFunction\b", re.I)
WRAPPER = re.compile(r"^(?:BUILD FAILED|AutomationTool was unable to run successfully)\b", re.I)


@dataclass
class Diagnostic:
    severity: str
    message: str
    line: int
    stage: str | None
    occurrences: int = 1


def read_log(path):
    with path.open("rb") as stream:
        encoding = "utf-16" if stream.peek(2).startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        with io.TextIOWrapper(stream, encoding=encoding, errors="replace") as decoded:
            yield from decoded


def summarize(path, limit):
    diagnostics = {}
    counts = Counter()
    stage = None
    exit_code = None
    build_result = None
    stack = []
    lines_read = 0
    for lines_read, raw in enumerate(read_log(path), 1):
        line = ANSI.sub("", raw).strip()
        line = PREFIX.sub("", line).strip()
        if match := STAGE.search(line):
            stage = match[1].lower()
        if match := EXIT.search(line):
            exit_code = int(match[1])
        if match := BUILD_RESULT.match(line):
            build_result = match[1].lower()
        if STACK.search(line):
            if len(stack) < 3 and line not in stack:
                stack.append(line[:300])
            continue
        match = COMPILER.search(line) or DIAGNOSTIC.search(line)
        if ASSERTION.search(line):
            severity = "fatal"
        elif match:
            severity = "fatal" if match[1].lower() == "fatal error" else match[1].lower()
        elif WRAPPER.match(line):
            severity = "error"
        else:
            continue
        counts[severity] += 1
        key = (severity, line, stage)
        if key in diagnostics:
            diagnostics[key].occurrences += 1
        else:
            diagnostics[key] = Diagnostic(severity, line[:500], lines_read, stage)

    ordered = sorted(diagnostics.values(), key=lambda item: ("fatal", "error", "warning").index(item.severity))
    if exit_code not in (None, 0) or counts["error"] or counts["fatal"] or (build_result or "").startswith("failed"):
        status = "failed"
    elif exit_code == 0 or build_result == "succeeded":
        status = "succeeded"
    else:
        status = "unknown"
    return {
        "status": status,
        "log": str(path),
        "lines_read": lines_read,
        "last_stage": stage,
        "automation_tool_exit_code": exit_code,
        "counts": {severity: counts[severity] for severity in ("fatal", "error", "warning")},
        "diagnostics": [asdict(item) for item in ordered[:limit]],
        "omitted_diagnostics": max(0, len(ordered) - limit),
        "callstack_excerpt": stack,
    }


def print_summary(result):
    counts = result["counts"]
    status = result["status"].upper()
    if result["last_stage"]:
        status += f" | last stage: {result['last_stage']}"
    if result["automation_tool_exit_code"] is not None:
        status += f" | AutomationTool exit: {result['automation_tool_exit_code']}"
    print(f"{status} | {counts['fatal']} fatal, {counts['error']} errors, {counts['warning']} warnings")
    for item in result["diagnostics"]:
        repeated = f" (x{item['occurrences']})" if item["occurrences"] > 1 else ""
        stage = f" [{item['stage']}]" if item["stage"] else ""
        print(f"{item['severity'].upper()} line {item['line']}{stage} | {item['message']}{repeated}")
    if result["omitted_diagnostics"]:
        print(f"{result['omitted_diagnostics']} additional distinct diagnostics in the full log")
    if result["callstack_excerpt"]:
        print("Call stack excerpt")
        for frame in result["callstack_excerpt"]:
            print(frame)
    print(f"Full log ({result['lines_read']:,} lines): {result['log']}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path, help="Path to an Unreal, UBT, or AutomationTool text log")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--limit", type=int, default=8, help="Maximum distinct diagnostics to show (default: 8)")
    args = parser.parse_args(argv)
    if args.limit < 0:
        parser.error("--limit must be zero or greater")
    try:
        result = summarize(args.log.resolve(), args.limit)
    except OSError as error:
        parser.exit(2, f"{parser.prog}: {error}\n")
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=True, indent=2))
    else:
        print_summary(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
