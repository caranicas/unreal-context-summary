"""Verify both Python distributions against the GitHub release manifest."""
import json
from pathlib import Path
import subprocess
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


def install_from_index(version):
    # PyPI's JSON endpoint can update before the Simple index used by pip.
    requirement = f"unreal-context-summary=={version}"
    for attempt in range(12):
        result = subprocess.run(
            [sys.executable, "-m", "pip", "install", "--disable-pip-version-check",
             "--no-cache-dir", "--index-url", "https://pypi.org/simple", requirement],
            stderr=subprocess.PIPE, text=True)
        if result.returncode == 0:
            return
        if attempt == 11 or f"No matching distribution found for {requirement}" not in result.stderr:
            raise SystemExit(result.stderr)
        print(f"Waiting for {requirement} on the package index", flush=True)
        time.sleep(10)


if __name__ == "__main__":
    wait_for_files(sys.argv[1], Path("SHA256SUMS").read_text(encoding="ascii"))
    install_from_index(sys.argv[1])
