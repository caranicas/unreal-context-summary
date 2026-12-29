"""Select, assemble and verify one release per merged commit. See RELEASING.md."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import zipfile

TAG = re.compile(r"v(\d+)\.(\d+)\.(\d+)")
LEVELS = ("major", "minor", "patch")
NAME = "unreal-context-summary"


def run(*args):
    return subprocess.check_output(args, text=True).strip()


def changed_paths(*revisions, cwd=None):
    data = subprocess.check_output(["git", "diff", "--name-only", "-z", "--no-renames", *revisions], cwd=cwd)
    return [os.fsdecode(path) for path in data.split(b"\0") if path]


def version_key(tag):
    return tuple(map(int, TAG.fullmatch(tag).groups()))


def change_level(labels, paths):
    choices = {label[8:] for label in labels if label.startswith("release:")}
    if choices:
        if len(choices) != 1 or not choices <= {*LEVELS, "skip"}:
            raise ValueError("Choose exactly one release:major, minor, patch or skip label")
        return choices.pop()
    for path in paths:
        if path.startswith(("docs/", "tests/", ".github/")) or (
                path.endswith(".md") and not path.startswith("skills/")):
            continue
        if path not in {".gitignore", "tools/benchmark.py", "tools/release.py", "tools/verify_pypi.py"}:
            return "patch"
    return "skip"


def bump(tag, level):
    numbers = list(version_key(tag))
    index = LEVELS.index(level)
    numbers[index] += 1
    numbers[index + 1:] = [0] * (2 - index)
    return "v" + ".".join(map(str, numbers))


def select_tag(sha, before, pulls, tags, paths):
    existing = [tag for tag, commit in tags.items() if commit == sha]
    if len(existing) == 1:
        return existing[0]
    matches = [pr for pr in pulls if pr["merged_at"] and pr["base"]["ref"] == "main"
               and pr["merge_commit_sha"] == sha]
    if len(matches) != 1 or existing:
        raise ValueError("Expected one merged PR and at most one release tag for this commit")
    level = change_level([label["name"] for label in matches[0]["labels"]], paths)
    if level == "skip":
        return ""
    latest = max(tags, key=version_key)
    if tags[latest] not in before:
        raise ValueError("A newer version already exists outside this commit's history")
    return bump(latest, level)


def plan():
    sha = os.environ["GITHUB_SHA"]
    repo = os.environ["GITHUB_REPOSITORY"]
    base = os.environ["BEFORE"]
    paths = changed_paths(base, sha)
    pulls = json.loads(run("gh", "api", f"repos/{repo}/commits/{sha}/pulls"))
    tags = {tag: run("git", "rev-list", "-1", tag)
            for tag in run("git", "tag", "--list", "v*").splitlines() if TAG.fullmatch(tag)}
    tag = select_tag(sha, set(run("git", "rev-list", base).splitlines()), pulls, tags, paths)
    print(f"Selected {tag or 'no release'} for {sha}")
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        print(f"tag={tag}", file=output)
        print(f"version={tag[1:]}", file=output)


def preview():
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    pr = event["pull_request"]
    paths = changed_paths(pr["base"]["sha"] + "..." + pr["head"]["sha"])
    level = change_level([label["name"] for label in pr["labels"]], paths)
    print(f"Release policy: {level}")
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
        print(f"Release policy on merge: **{level}**", file=summary)


def assets(tag):
    if not TAG.fullmatch(tag):
        raise ValueError("Expected vMAJOR.MINOR.PATCH")
    base = NAME.replace("-", "_") + "-" + tag[1:]
    return {base + ".tar.gz", base + "-py3-none-any.whl",
            *(f"{NAME}-{target}.zip" for target in ("linux-x64", "macos-arm64", "windows-x64", "skill"))}


def hashes(folder):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in folder.iterdir() if p.is_file()}


def assemble(folder, tag):
    with zipfile.ZipFile(folder / f"{NAME}-skill.zip", "w") as archive:
        archive.write(f"skills/{NAME}/SKILL.md", f"{NAME}/SKILL.md")
    files = hashes(folder)
    if files.keys() != assets(tag):
        raise ValueError(f"Unexpected or missing release assets: {files.keys() ^ assets(tag)}")
    (folder / "SHA256SUMS").write_text(
        "".join(f"{files[name]}  {name}\n" for name in sorted(files)), encoding="ascii")


def release(tag, folder=Path("artifacts")):
    sha = os.environ["GITHUB_SHA"]
    assemble(folder, tag)
    releases = json.loads(run("gh", "api", "--paginate", "--slurp", "repos/{owner}/{repo}/releases"))
    found = next((r for page in releases for r in page if r["tag_name"] == tag), None)
    if found and not found["draft"]:
        if run("git", "rev-list", "-1", tag) != sha:
            raise ValueError("Refusing to replace an existing release")
        print(f"Reusing published assets for {tag}")
        return
    # A failed-job retry can reuse a plan made before another release shipped.
    current = set(filter(TAG.fullmatch, run("git", "tag", "--list", "v*").splitlines()))
    ancestors = set(run("git", "tag", "--merged", sha, "--list", "v*").splitlines())
    if current - ancestors or any(version_key(other) >= version_key(tag) for other in current):
        raise ValueError("Stale plan or conflicting tag. Refusing to change the latest release.")
    if found and found["target_commitish"] != sha:
        raise ValueError("A different commit owns this draft")
    if not found:
        run("gh", "release", "create", tag, "--draft", "--target", sha, "--generate-notes")
    run("gh", "release", "upload", tag, "--clobber", *sorted(folder.iterdir()))
    remote = json.loads(run("gh", "release", "view", tag, "--json", "assets"))["assets"]
    if {item["name"]: item["digest"] for item in remote} != {
            name: "sha256:" + digest for name, digest in hashes(folder).items()}:
        raise ValueError("Uploaded assets do not match local checksums")
    run("gh", "release", "edit", tag, "--draft=false", "--latest")


if __name__ == "__main__":
    if sys.argv[1] == "preview":
        preview()
    elif sys.argv[1] == "plan":
        plan()
    elif sys.argv[1] == "release":
        release(sys.argv[2])
    else:
        raise SystemExit("Expected preview, plan or release")
