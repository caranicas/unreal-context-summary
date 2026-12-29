"""Verify both Python distributions against the GitHub release manifest."""
import json
from pathlib import Path
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen


def verify(version, manifest, urls):
    base = f"unreal_context_summary-{version}"
    names = {base + "-py3-none-any.whl", base + ".tar.gz"}
    expected = {name: digest for digest, name in
                (line.split() for line in manifest.splitlines()) if name in names}
    if expected.keys() != names:
        raise ValueError("Release manifest is incomplete")
    actual = {item["filename"]: item["digests"]["sha256"] for item in urls}
    if any(actual[name] != expected[name] for name in actual.keys() & names):
        raise ValueError("PyPI file digest differs from the release")
    return actual == expected


def wait_for_files(version, manifest):
    url = f"https://pypi.org/pypi/unreal-context-summary/{version}/json"
    for attempt in range(12):
        if attempt:
            time.sleep(10)
        try:
            with urlopen(url, timeout=15) as response:
                if verify(version, manifest, json.load(response)["urls"]):
                    print("Verified both PyPI distributions")
                    break
        except (URLError, TimeoutError) as error:
            print(error)
    else:
        raise SystemExit("Timed out waiting for the complete PyPI release")


if __name__ == "__main__":
    wait_for_files(sys.argv[1], Path("SHA256SUMS").read_text(encoding="ascii"))
