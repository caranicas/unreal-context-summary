# Unreal Context Summary

Save coding-agent tokens by turning Unreal Engine logs into short build, cook, package, and editor diagnostics. The CLI reads the log locally and prints the most actionable lines with references back to the original file. It works with an existing log and leaves that file intact.

## Install

Python 3.10 or later is required. There are no runtime dependencies beyond Python.

```sh
python -m pip install git+https://github.com/caranicas/unreal-context-summary.git
```

From a local checkout, use `python -m pip install .` or run `python unreal_context_summary.py` directly.

## Use

```sh
unreal-context-summary Saved/Logs/MyGame.log
unreal-context-summary /path/to/AutomationTool/Log.txt --limit 5
unreal-context-summary /path/to/UnrealBuildTool/Log.txt --format json
```

The summary gives you the run status, the last recognized AutomationTool stage, diagnostic counts, and the log path. Fatal messages and errors appear before warnings. Identical messages in the same stage are grouped with an occurrence count, and the first occurrence includes a log line number. When present, up to three recognized call-stack entries are shown separately.

For example, a failed cook might read:

```text
FAILED | last stage: cook | AutomationTool exit: 25 | 0 fatal, 2 errors, 0 warnings
ERROR line 418 [cook] | LogCook: Error: Unable to load /Game/Maps/Arena (x2)
Full log (1,240 lines): C:\logs\Log.txt
```

`UNKNOWN` means the log has neither a recognized failure nor a UBT or AutomationTool success marker. Editor logs often look like this. The CLI exits with `0` when it can summarize the log, even if the Unreal run failed. In CI, keep the original build process exit code and use the summary for diagnostics.

## Track estimated token savings

Each summarization appends a small local aggregate record (timestamp, local date, run status, line count, decoded UTF-8 input bytes, output bytes, and estimated tokens saved at ~4 bytes per token) without storing log paths or message text.

```sh
unreal-context-summary --stats
unreal-context-summary --stats --daily
unreal-context-summary --stats --daily --days 7 --format json
```

- Pass `--no-stats` or set `UNREAL_CONTEXT_SUMMARY_NO_STATS=1` to skip recording a run.
- Pass `--stats-file <path>` or set `UNREAL_CONTEXT_SUMMARY_STATS_FILE` to change where the local JSONL ledger is stored. By default it uses `%LOCALAPPDATA%\unreal-context-summary\usage.jsonl` on Windows and `${XDG_STATE_HOME:-~/.local/state}/unreal-context-summary/usage.jsonl` on macOS/Linux.
- Recording stats is best-effort: if the ledger path is read-only or unavailable, log summarization still succeeds.

This tool recognizes common Unreal log categories, AutomationTool stage markers, and MSVC and Clang-style diagnostics. It processes one local text file at a time. A clean summary cannot certify that a build, test suite, or validation run completed beyond the evidence in that file.

## License

[MIT](LICENSE).
