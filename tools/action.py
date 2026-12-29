"""Run under GitHub Actions using the module bundled with the action."""
import os
from pathlib import Path
import secrets
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from unreal_context_summary import format_summary, summarize

limit = int(os.environ["UCS_LIMIT"])
if limit < 0:
    raise SystemExit("limit must be nonnegative")
result = summarize(Path(os.environ["UCS_LOG"]).resolve(), limit)
# Keep C++ scope operators intact while preventing log text from issuing commands.
token = secrets.token_hex(32)
print(f"::stop-commands::{token}")
print(format_summary(result))
print(f"::{token}::")
with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
    output.write(f"status={result['status']}\n")
