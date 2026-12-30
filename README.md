# Unreal Context Summary

Find the first errors in an Unreal Engine build, cook, package, or editor log. The command groups repeated messages and gives you line numbers for follow-up. It reads the file locally and leaves it intact. You can run it on a machine without Unreal Engine or an AI assistant.

## Install

### Python 3.10 or later

Install [Unreal Context Summary from PyPI](https://pypi.org/project/unreal-context-summary/) in a virtual environment. The package uses only the Python standard library.

```sh
python -m pip install unreal-context-summary
unreal-context-summary --version
```

To update, run `python -m pip install --upgrade unreal-context-summary`. If the command is outside your PATH, use `python -m unreal_context_summary` with the same interpreter you installed into.

### Standalone download

Download a ZIP from [GitHub Releases](https://github.com/caranicas/unreal-context-summary/releases/latest). Choose Windows x64, Linux x64 (built on Ubuntu 22.04), or macOS Apple silicon. These builds include Python. They are unsigned and the macOS binary is not notarized. If your device blocks unsigned apps, use the Python package.

Compare the ZIP's SHA-256 digest with the release's `SHA256SUMS` using `Get-FileHash` on Windows or `shasum -a 256` on macOS and Linux. Extract the ZIP. From the extracted directory, run `.\unreal-context-summary.exe --version` in PowerShell or `./unreal-context-summary --version` on Unix. Use `chmod +x unreal-context-summary` if the executable bit was lost. Put the program on your PATH to use the commands below.

### Install from a release file or source

For an offline install, download the wheel from the GitHub release. Use its exact filename in place of the example below.

```sh
python -m pip install unreal_context_summary-0.3.1-py3-none-any.whl
```

To install the latest main branch with Git, run the following command.

```sh
python -m pip install git+https://github.com/caranicas/unreal-context-summary.git
```

From a local checkout or unpacked source archive, use `python -m pip install .` or run `python unreal_context_summary.py` directly.

## Try a failed cook

From the source directory, run the [sample log](https://github.com/caranicas/unreal-context-summary/blob/main/examples/cook.log) through the installed command. The sample uses synthetic data and `--no-stats` keeps it out of your usage history.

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

For a crash, look for a **Detail** line below the fatal message. The first occurrence can include one adjacent continuation line with its own line number and up to 500 characters. In JSON, look for `detail.line` and `detail.message` on the diagnostic. Check the original log if the explanation spans more lines.

For automation runs, the CLI puts failed expectations ahead of ordinary errors. The JSON `automation` field contains observed pass, failure and other result counts, the reported queue total and exit evidence. It is null when the CLI recognizes no automation evidence. An automation suite can establish success when at least one test passed, the pass count matches the completed queue total, and a clean test exit follows. A failed test or recognized error overrides a clean exit.

`UNKNOWN` means the log lacks conclusive evidence. Editor logs often look like this. The CLI exits with `0` when it can summarize the log, even if the Unreal run failed. In CI, keep the original build process exit code and check the test report against the tests you expected to run.

## Use with a coding agent

Install the CLI where the agent runs. Extract `unreal-context-summary-skill.zip` from the release into your agent's skills directory, or copy [skills/unreal-context-summary](https://github.com/caranicas/unreal-context-summary/tree/main/skills/unreal-context-summary) from a checkout. For a project using Codex, the destination is `.agents/skills/unreal-context-summary/SKILL.md`. Start a new session and ask the agent to use the skill on a log. The skill disables local stats for its calls.

For agents without skills, add this to the project's instructions.

> Run `unreal-context-summary "<log>" --no-stats` first. Check the original lines around the first actionable diagnostic and report the evidence. Keep the original build exit code and test reports.

## Use in GitHub Actions

Add this step after your build on a runner with Bash and Python 3.10+ available as `python`. Supply a log path relative to the workspace or an absolute path. Use logs you can disclose to everyone who can read the workflow output.

```yaml
- name: Summarize Unreal log
  if: always() && hashFiles('Saved/Logs/MyGame.log') != ''
  id: unreal
  uses: caranicas/unreal-context-summary@v0.3.1
  with:
    log: Saved/Logs/MyGame.log
    limit: '5'
```

The [Action](https://github.com/caranicas/unreal-context-summary/blob/main/action.yml) prints the summary without recording stats. Read `steps.unreal.outputs.status` for `failed`, `succeeded`, or `unknown`. A failed Unreal run can produce a successful summary step. Missing files and invalid limits fail the step.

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

## How much context did Codex use?

In a small pilot, starting with the 0.4.0 candidate saved **65,238 input tokens (30.6%)** across five sanitized Unreal logs compared with starting with targeted shell searches or file reads. The search sessions used 213,161 input tokens in total, 0.3.1 used 205,124 and the candidate used 147,923.

![Total Codex input tokens across five logs for each method](https://raw.githubusercontent.com/caranicas/unreal-context-summary/9971922cd284e4dadf039f049841d2038b2b6d99/docs/codex-pilot.svg)

Each method ran once per log in a fresh Codex session with the same model and reasoning effort. We varied method order and allowed targeted follow-up reads. All 15 sessions reported the expected outcome and an accepted diagnostic line (or no error on success). The candidate needed one command on four of five logs, up from one of five with 0.3.1.

| Log | Search input tokens | 0.4.0 candidate input tokens | Reduction |
| --- | ---: | ---: | ---: |
| Passing test suite | 47,108 | 26,728 | 43.3% |
| Array bounds failure | 40,739 | 26,773 | 34.3% |
| Asset rename failure | 42,380 | 26,830 | 36.7% |
| Invalid package name | 40,877 | 26,738 | 34.6% |
| Failing test suite | 42,057 | 40,854 | 2.9% |

Codex reported these totals for the entire task, including cached input. Command output fell from 74,197 to 3,659 bytes (95.1%), but prompts and other session context still used tokens. The five cases give a sense of the variation. Cache reuse and the number of follow-up reads can change the results, so the percentages do not predict your bill.

## Reproduce the benchmark

Run `python tools/benchmark.py` from the repository root. The [benchmark](https://github.com/caranicas/unreal-context-summary/blob/main/tools/benchmark.py) generates three synthetic logs with 1,000 routine lines each. It checks the outcome, first diagnostic, line number and repeat count. It measures UTF-8 bytes with LF line endings and a fixed filename.

| Case | Full log | Numbered matching lines | Summary |
| --- | ---: | ---: | ---: |
| Compiler error | 30,080 | 95 | 176 |
| Cook error repeated 200 times | 39,653 | 10,663 | 204 |
| Successful run with one warning | 30,061 | 71 | 142 |

The search keeps lines matching `error|warning|fatal|failed|result:|exitcode` without regard to case. Search returns fewer bytes for isolated messages. Grouping helps most with repeated failures. These figures measure text size only. They omit follow-up reads, model tokens and diagnosis time.

## Test and release a change

Merge a qualifying pull request to build and publish a new version. The [release guide](https://github.com/caranicas/unreal-context-summary/blob/main/RELEASING.md) covers version labels, automatic checks, skipped releases and safe retries.

Run `python -m unittest discover -s tests` from a checkout. To check packaging in a fresh virtual environment, run these commands with an empty `dist` directory.

```sh
python -m pip install build twine
python -m build
python -m twine check --strict "dist/*"
python -m pip install --no-index --find-links dist unreal-context-summary
python tests/check_install.py
```

## License

[MIT](https://github.com/caranicas/unreal-context-summary/blob/main/LICENSE).
