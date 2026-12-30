"""Read Unreal logs and report the diagnostics a developer needs first."""

import argparse
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
import io
import json
import os
from pathlib import Path
import re

try:
    from _unreal_context_summary_version import __version__
except ImportError:
    __version__ = "unbuilt"

ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
PREFIX = re.compile(r"^(?:\[(?!Callstack\])[^\]]+\]\s*)+|^(?:UATHelper|RunUAT):\s+(?:(?:Packaging|Cooking|Building|Deploying)(?: \([^)]*\))?:\s+)?", re.I)
EXIT = re.compile(r"\bAutomationTool exiting with ExitCode\s*=\s*(-?\d+)", re.I)
BUILD_RESULT = re.compile(r"^Result:\s*(Succeeded|Failed\b.*)", re.I)
STAGE = re.compile(r"\*{3,}\s*(BUILD|COOK|STAGE|PACKAGE|DEPLOY|ARCHIVE) COMMAND STARTED", re.I)
DIAGNOSTIC = re.compile(r"\b(fatal error|error|warning):\s*(.+)$", re.I)
COMPILER = re.compile(r"\b(fatal error|error|warning)\s+([A-Z]+\d+):\s*(.+)$", re.I)
ASSERTION = re.compile(r"(?:Assertion failed:|Fatal error:|Unhandled Exception:|LowLevelFatalError)", re.I)
CRASH_PREFIX = re.compile(r"(?:Log\w+:\s*)?(?:Error:\s*)?(?:appError called:\s*)?", re.I)
STACK = re.compile(r"\[Callstack\]|\bUnknownFunction\b", re.I)
WRAPPER = re.compile(r"^(?:BUILD FAILED|AutomationTool was unable to run successfully)\b", re.I)
STATS_PATH_ENV = "UNREAL_CONTEXT_SUMMARY_STATS_FILE"
NO_STATS_ENV = "UNREAL_CONTEXT_SUMMARY_NO_STATS"
TEST_RESULT = re.compile(r"^LogAutomationController:\s*(?:\w+:\s*)?Test Completed\.\s+Result=\{(\w+)\}", re.I)
QUEUE = re.compile(r"^LogAutomationCommandLine:.*?Automation Test Queue Empty\s+([0-9]{1,9}) tests? performed", re.I)
TEST_EXIT = re.compile(r"^LogAutomationCommandLine:.*?TEST COMPLETE\.\s*EXIT CODE:\s*(-?[0-9]{1,9})\b", re.I)
ENGINE_EXIT = re.compile(r"^LogWindows:\s*FPlatformMisc::RequestExitWithStatus\(\d+,\s*(-?[0-9]{1,9}),.*GScopedTestExit", re.I)
EXPECTED = re.compile(r"^LogAutomationController:\s*Error:\s*Expected\b", re.I)


@dataclass
class Automation:
    passed: int = 0
    failed: int = 0
    other: int = 0
    performed: int | None = None
    queue_line: int | None = None
    exit_code: int | None = None
    exit_line: int | None = None

    def observe(self, line, number):
        if result := TEST_RESULT.match(line):
            outcome = result[1].lower()
            if outcome == "success":
                self.passed += 1
            elif outcome in ("fail", "failed"):
                self.failed += 1
            else:
                self.other += 1
            self.performed = self.queue_line = None
        elif queue := QUEUE.match(line):
            self.performed = int(queue[1])
            self.queue_line = number
        elif exit_match := TEST_EXIT.match(line) or ENGINE_EXIT.match(line):
            if not self.exit_code:
                self.exit_code = int(exit_match[1])
                self.exit_line = number

    def complete(self):
        return (self.passed > 0 and not self.other and not self.failed and self.passed == self.performed
                and self.exit_code == 0 and self.exit_line > self.queue_line)


@dataclass
class Diagnostic:
    severity: str
    message: str
    line: int
    stage: str | None
    occurrences: int = 1
    detail: dict | None = None

    def priority(self):
        if self.severity == "fatal":
            return 0
        if self.severity == "warning":
            return 3
        return 1 if EXPECTED.match(self.message) else 2

    def export(self):
        return {k: v for k, v in asdict(self).items() if k != "detail" or v is not None}


def estimate_tokens(byte_count):
    return max(0, round(byte_count / 4))


def default_stats_path():
    override = os.environ.get(STATS_PATH_ENV, "").strip()
    if override:
        return Path(override).expanduser()
    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
        if local_app_data:
            return Path(local_app_data) / "unreal-context-summary" / "usage.jsonl"
        return Path.home() / ".unreal-context-summary" / "usage.jsonl"
    xdg_state = os.environ.get("XDG_STATE_HOME", "").strip()
    base = Path(xdg_state).expanduser() if xdg_state else Path.home() / ".local" / "state"
    return base / "unreal-context-summary" / "usage.jsonl"


def _resolve_stats_path(stats_path=None):
    if stats_path is not None:
        return Path(stats_path).expanduser()
    return default_stats_path()


def stats_disabled():
    return os.environ.get(NO_STATS_ENV, "").strip().lower() in {"1", "true", "yes", "on"}


def read_log(path):
    with path.open("rb") as stream:
        encoding = "utf-16" if stream.peek(2).startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        with io.TextIOWrapper(stream, encoding=encoding, errors="replace") as decoded:
            yield from decoded


def summarize(path, limit):
    diagnostics = {}
    automation = Automation()
    pending = None
    counts = Counter()
    stage = None
    exit_code = None
    build_result = None
    stack = []
    lines_read = 0
    input_bytes = 0
    for lines_read, raw in enumerate(read_log(path), 1):
        input_bytes += len(raw.encode("utf-8"))
        plain = ANSI.sub("", raw).strip()
        line = PREFIX.sub("", plain).strip()
        previous, pending = pending, None
        automation.observe(line, lines_read)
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
        crash = ASSERTION.search(line)
        if crash:
            severity = "fatal"
        elif match:
            severity = "fatal" if match[1].lower() == "fatal error" else match[1].lower()
        elif WRAPPER.match(line):
            severity = "error"
        else:
            if (previous and line and not plain.startswith("[") and not PREFIX.match(line)
                    and not re.match(r"(?:Log\w+:|\[)", line, re.I)
                    and not (STAGE.search(line) or EXIT.search(line) or BUILD_RESULT.match(line))):
                previous.detail = {"line": lines_read, "message": line[:500]}
            continue
        counts[severity] += 1
        key = (severity, line, stage)
        if key in diagnostics:
            diagnostics[key].occurrences += 1
        else:
            diagnostics[key] = Diagnostic(severity, line[:500], lines_read, stage)
            if crash and CRASH_PREFIX.fullmatch(line[:crash.start()]):
                pending = diagnostics[key]

    ordered = sorted(diagnostics.values(), key=Diagnostic.priority)
    if (exit_code not in (None, 0) or counts["error"] or counts["fatal"] or (build_result or "").startswith("failed")
            or automation.failed or automation.exit_code):
        status = "failed"
    elif exit_code == 0 or build_result == "succeeded" or automation.complete():
        status = "succeeded"
    else:
        status = "unknown"
    return {
        "status": status,
        "log": str(path),
        "lines_read": lines_read,
        "input_bytes": input_bytes,
        "last_stage": stage,
        "automation_tool_exit_code": exit_code,
        "counts": {severity: counts[severity] for severity in ("fatal", "error", "warning")},
        "diagnostics": [item.export() for item in ordered[:limit]],
        "automation": asdict(automation) if automation != Automation() else None,
        "omitted_diagnostics": max(0, len(ordered) - limit),
        "callstack_excerpt": stack,
    }


def format_summary(result):
    lines = []
    counts = result["counts"]
    status = result["status"].upper()
    if result["last_stage"]:
        status += f" | last stage: {result['last_stage']}"
    if result["automation_tool_exit_code"] is not None:
        status += f" | AutomationTool exit: {result['automation_tool_exit_code']}"
    lines.append(f"{status} | {counts['fatal']} fatal, {counts['error']} errors, {counts['warning']} warnings")
    if tests := result.get("automation"):
        evidence = f"Automation | {tests['passed']} passed, {tests['failed']} failed, {tests['other']} other"
        if tests["queue_line"]:
            evidence += f" | {tests['performed']} performed at line {tests['queue_line']}"
        if tests["exit_line"]:
            evidence += f" | exit {tests['exit_code']} at line {tests['exit_line']}"
        lines.append(evidence)
    for item in result["diagnostics"]:
        repeated = f" (x{item['occurrences']})" if item["occurrences"] > 1 else ""
        stage = f" [{item['stage']}]" if item["stage"] else ""
        lines.append(f"{item['severity'].upper()} line {item['line']}{stage} | {item['message']}{repeated}")
        if detail := item.get("detail"):
            lines.append(f"  Detail line {detail['line']} | {detail['message']}")
    if result["omitted_diagnostics"]:
        lines.append(f"{result['omitted_diagnostics']} additional distinct diagnostics in the full log")
    if result["callstack_excerpt"]:
        lines.append("Call stack excerpt")
        lines.extend(result["callstack_excerpt"])
    lines.append(f"Full log ({result['lines_read']:,} lines): {result['log']}")
    return "\n".join(lines)


def print_summary(result):
    print(format_summary(result))


def build_usage_record(result, output_text, output_format, *, now=None):
    stamp = now or datetime.now().astimezone()
    input_bytes = max(0, int(result.get("input_bytes", 0)))
    output_bytes = len((output_text + "\n").encode("utf-8"))
    saved_bytes = max(0, input_bytes - output_bytes)
    input_tokens = estimate_tokens(input_bytes)
    output_tokens = estimate_tokens(output_bytes)
    saved_tokens = max(0, input_tokens - output_tokens)
    return {
        "ts": stamp.isoformat(timespec="seconds"),
        "date": stamp.date().isoformat(),
        "status": result["status"],
        "format": output_format,
        "lines_read": int(result["lines_read"]),
        "input_bytes": input_bytes,
        "output_bytes": output_bytes,
        "saved_bytes": saved_bytes,
        "input_tokens_est": input_tokens,
        "output_tokens_est": output_tokens,
        "saved_tokens_est": saved_tokens,
    }


def record_usage(record, stats_path=None, *, source=None):
    try:
        target = _resolve_stats_path(stats_path)
        if source is not None and target.exists() and target.samefile(source):
            return False
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=True) + "\n")
    except (OSError, RuntimeError):
        return False
    return True


def _aggregate_bucket(records):
    runs = len(records)
    lines_read = sum(r["lines_read"] for r in records)
    input_bytes = sum(r["input_bytes"] for r in records)
    output_bytes = sum(r["output_bytes"] for r in records)
    saved_bytes = sum(r["saved_bytes"] for r in records)
    input_tokens = sum(r["input_tokens_est"] for r in records)
    output_tokens = sum(r["output_tokens_est"] for r in records)
    saved_tokens = sum(r["saved_tokens_est"] for r in records)
    savings_pct = round(100.0 * saved_bytes / input_bytes, 2) if input_bytes > 0 else 0.0
    return {
        "runs": runs,
        "lines_read": lines_read,
        "input_bytes": input_bytes,
        "output_bytes": output_bytes,
        "saved_bytes": saved_bytes,
        "input_tokens_est": input_tokens,
        "output_tokens_est": output_tokens,
        "saved_tokens_est": saved_tokens,
        "savings_pct": savings_pct,
    }


def _reject_json_constant(token):
    raise ValueError(f"Unsupported JSON constant: {token}")


def _nonneg_int(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("Expected a nonnegative integer")
    return value


def _parse_record(line):
    row = json.loads(line, parse_constant=_reject_json_constant)
    if not isinstance(row, dict):
        return None
    day_str = row.get("date")
    if day_str is None:
        ts = row.get("ts")
        if not isinstance(ts, str):
            return None
        day_str = datetime.fromisoformat(ts).date().isoformat()
    elif not isinstance(day_str, str):
        return None
    day = date.fromisoformat(day_str)
    input_bytes = _nonneg_int(row["input_bytes"])
    output_bytes = _nonneg_int(row["output_bytes"])
    lines_read = _nonneg_int(row.get("lines_read", 0))
    saved_bytes = min(input_bytes, _nonneg_int(row.get("saved_bytes", max(0, input_bytes - output_bytes))))
    input_tokens = _nonneg_int(row.get("input_tokens_est", estimate_tokens(input_bytes)))
    output_tokens = _nonneg_int(row.get("output_tokens_est", estimate_tokens(output_bytes)))
    saved_tokens = min(input_tokens, _nonneg_int(row.get("saved_tokens_est", max(0, input_tokens - output_tokens))))
    return {
        "date": day.isoformat(),
        "lines_read": lines_read,
        "input_bytes": input_bytes,
        "output_bytes": output_bytes,
        "saved_bytes": saved_bytes,
        "input_tokens_est": input_tokens,
        "output_tokens_est": output_tokens,
        "saved_tokens_est": saved_tokens,
    }


def load_stats(stats_path=None, *, days=None, today=None):
    target = _resolve_stats_path(stats_path)
    if target.exists() and not target.is_file():
        raise IsADirectoryError(f"Stats path is not a regular file: {target}")
    cutoff = None
    if days is not None:
        if isinstance(days, bool) or not isinstance(days, int) or days <= 0:
            raise ValueError("days must be a positive integer")
        anchor = today or datetime.now().astimezone().date()
        max_span = (anchor - date.min).days
        cutoff = date.min.isoformat() if (days - 1) >= max_span else (anchor - timedelta(days=days - 1)).isoformat()

    records = []
    skipped = 0
    if target.is_file():
        with target.open(encoding="utf-8", errors="replace") as handle:
            for raw in handle:
                stripped = raw.strip()
                if not stripped:
                    continue
                try:
                    parsed = _parse_record(stripped)
                except (ValueError, KeyError, TypeError, OverflowError):
                    parsed = None
                if parsed is None:
                    skipped += 1
                    continue
                if cutoff is not None and parsed["date"] < cutoff:
                    continue
                records.append(parsed)

    by_day = defaultdict(list)
    for rec in records:
        by_day[rec["date"]].append(rec)

    daily = [{"date": day, **_aggregate_bucket(by_day[day])} for day in sorted(by_day)]
    return {
        "summary": _aggregate_bucket(records),
        "daily": daily,
        "stats_file": str(target),
        "skipped_records": skipped,
    }


def format_stats(stats, *, show_daily=False):
    summary = stats["summary"]
    lines = [
        f"Unreal Context Summary stats | {summary['runs']:,} runs | "
        f"{summary['saved_tokens_est']:,} estimated tokens saved | "
        f"{summary['saved_bytes']:,} of {summary['input_bytes']:,} bytes saved "
        f"({summary['savings_pct']:.1f}%) | {summary['lines_read']:,} lines read"
    ]
    if show_daily:
        if not stats["daily"]:
            lines.append("No daily usage recorded.")
        else:
            for row in stats["daily"]:
                lines.append(
                    f"  {row['date']} | {row['runs']:,} runs | "
                    f"{row['saved_tokens_est']:,} est. tokens saved | "
                    f"{row['input_bytes']:,} -> {row['output_bytes']:,} bytes ({row['savings_pct']:.1f}%)"
                )
    if stats["skipped_records"]:
        lines.append(f"Skipped unreadable records: {stats['skipped_records']}")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=f"unreal-context-summary {__version__}")
    parser.add_argument("log", nargs="?", type=Path, help="Path to an Unreal, UBT, or AutomationTool text log")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--limit", type=int, default=8, help="Maximum distinct diagnostics to show (default: 8)")
    parser.add_argument("--stats", action="store_true", help="Show recorded usage and estimated token savings")
    parser.add_argument("--daily", action="store_true", help="Include per-day breakdown with --stats")
    parser.add_argument("--days", type=int, default=None, help="Limit --stats to the last N local calendar days")
    parser.add_argument("--no-stats", action="store_true", help="Do not record usage stats for this run")
    parser.add_argument("--stats-file", type=Path, default=None, help="Override path to the local JSONL stats file")
    args = parser.parse_args(argv)

    if args.limit < 0:
        parser.error("--limit must be zero or greater")
    if args.stats:
        if args.log is not None:
            parser.error("cannot combine --stats with a log path")
        if args.days is not None and args.days <= 0:
            parser.error("--days must be a positive integer")
        try:
            stats = load_stats(args.stats_file, days=args.days)
        except (OSError, RuntimeError, ValueError) as error:
            parser.exit(2, f"{parser.prog}: {error}\n")
        if args.format == "json":
            print(json.dumps(stats, ensure_ascii=True, indent=2))
        else:
            print(format_stats(stats, show_daily=args.daily))
        return 0

    if args.log is None:
        parser.error("provide a log path or --stats")
    if args.daily:
        parser.error("--daily requires --stats")
    if args.days is not None:
        parser.error("--days requires --stats")

    try:
        result = summarize(args.log.resolve(), args.limit)
    except OSError as error:
        parser.exit(2, f"{parser.prog}: {error}\n")
    rendered = json.dumps(result, ensure_ascii=True, indent=2) if args.format == "json" else format_summary(result)
    print(rendered)
    if not args.no_stats and not stats_disabled():
        record_usage(build_usage_record(result, rendered, args.format), args.stats_file, source=args.log)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
