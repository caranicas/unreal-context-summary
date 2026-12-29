# Unreal Context Summary

Find the first errors in an Unreal Engine build, cook, package, or editor log. The command groups repeated messages and gives you line numbers for follow-up. It reads the file locally and leaves it intact. You can run it on a machine without Unreal Engine or an AI assistant.

## Install

Use Python 3.10 or later in a virtual environment. Installing from GitHub requires Git. There are no runtime dependencies beyond Python.

```sh
python -m pip install git+https://github.com/caranicas/unreal-context-summary.git
```

From a local checkout or unpacked source archive, use `python -m pip install .` or run `python unreal_context_summary.py` directly. If the command is outside your PATH, use `python -m unreal_context_summary` with the same interpreter you installed into.

## Try a failed cook

From the source directory, run the [sample log](examples/cook.log) through the installed command. The sample uses synthetic data and `--no-stats` keeps it out of your usage history.

```sh
unreal-context-summary examples/cook.log --no-stats
```

```text
FAILED | last stage: cook | AutomationTool exit: 25 | 0 fatal, 2 errors, 1 warnings
ERROR line 3 [cook] | LogCook: Error: Unable to load /Game/Maps/Arena (x2)
WARNING line 2 [cook] | LogCook: Warning: Slow save
```

The last line gives the full path to the original log. Start at line 3 to investigate the missing map.

## Use

```sh
unreal-context-summary Saved/Logs/MyGame.log
unreal-context-summary /path/to/AutomationTool/Log.txt --limit 5
unreal-context-summary /path/to/UnrealBuildTool/Log.txt --format json
```

The summary gives you the run status, the last recognized AutomationTool stage, diagnostic counts, and the log path. Fatal messages and errors appear before warnings. Identical messages in the same stage are grouped with an occurrence count, and the first occurrence includes a log line number. When present, up to three recognized call-stack entries are shown separately.

For an agent, start with the summary and read the lines around a reported diagnostic when you need context. Check `omitted_diagnostics` in JSON to see how many distinct messages were left out. The default limit is eight. Review paths and log excerpts for sensitive information before sharing the output.

`UNKNOWN` means the log has neither a recognized failure nor a UBT or AutomationTool success marker. Editor logs often look like this. The CLI exits with `0` when it can summarize the log, even if the Unreal run failed. In CI, keep the original build process exit code and use the summary for diagnostics.

## Track estimated token savings

Each summarization appends a small local aggregate record (timestamp, local date, run status, line count, decoded UTF-8 input bytes, output bytes, and estimated tokens saved at ~4 bytes per token) without storing log paths or message text.

The estimate compares the summary with sending the entire log. An agent that would otherwise read a few matching lines may save less or even use more. The tool has no access to model usage or billing records.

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
