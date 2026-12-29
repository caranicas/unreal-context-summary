"""Run under GitHub Actions using the module bundled with the action."""
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from unreal_context_summary import format_summary, summarize

limit = int(os.environ["UCS_LIMIT"])
if limit < 0:
    raise SystemExit("limit must be nonnegative")
result = summarize(Path(os.environ["UCS_LOG"]).resolve(), limit)
# Escape workflow command delimiters in arbitrary log text.
print(format_summary(result).replace("::", ": :").replace("##[", "# #["))
with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
    output.write(f"status={result['status']}\n")
