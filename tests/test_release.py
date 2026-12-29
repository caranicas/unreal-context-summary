import io
import json
from subprocess import CompletedProcess
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools import release
from tools.verify_pypi import install_from_index, verify, wait_for_files


class ReleaseTests(unittest.TestCase):
    @patch("time.sleep")
    @patch("tools.verify_pypi.subprocess.run")
    def test_delayed_index_and_terminal_failures(self, run, sleep):
        requirement = "unreal-context-summary==0.3.1"
        missing = CompletedProcess([], 1, stderr=f"ERROR: No matching distribution found for {requirement}")
        run.side_effect = [missing, CompletedProcess([], 0)]
        install_from_index("0.3.1")
        sleep.assert_called_once_with(10)
        self.assertEqual(run.call_args.args[0][-1], requirement)
        run.side_effect = [CompletedProcess([], 1, stderr="hash mismatch")]
        with self.assertRaisesRegex(SystemExit, "hash mismatch"):
            install_from_index("0.3.1")
        run.reset_mock()
        run.side_effect = [missing] * 12
        with self.assertRaisesRegex(SystemExit, "No matching distribution"):
            install_from_index("0.3.1")
        self.assertEqual(run.call_count, 12)

    def test_policy(self):
        for path in ["README.md", "docs/api.md", "tests/test_release.py",
                     ".github/dependabot.yml", "tools/benchmark.py"]:
            self.assertEqual(release.change_level([], [path]), "skip")
        for path in ["unreal_context_summary.py", "skills/example/SKILL.md", "action.yml", "pyproject.toml"]:
            self.assertEqual(release.change_level(["documentation"], ["README.md", path]), "patch")
        for level, expected in [("major", "v1.0.0"), ("minor", "v0.4.0"), ("patch", "v0.3.10")]:
            choice = release.change_level(["release:" + level], ["README.md"])
            self.assertEqual(release.bump("v0.3.9", choice), expected)
        self.assertEqual(release.change_level(["release:skip"], ["code.py"]), "skip")
        for labels in [["release:typo"], ["release:minor", "release:major"]]:
            with self.assertRaises(ValueError):
                release.change_level(labels, [])
        with self.assertRaises(ValueError):
            release.assets("latest")

    def test_preview_path_selection(self):
        with tempfile.TemporaryDirectory() as folder:
            event = Path(folder) / "event"
            summary = Path(folder) / "summary"
            event.write_text(json.dumps({"pull_request": {
                "base": {"sha": "base"}, "head": {"sha": "head"}, "labels": []}}))
            with patch.dict("os.environ", {"GITHUB_EVENT_PATH": str(event),
                                          "GITHUB_STEP_SUMMARY": str(summary)}), patch.object(
                    release, "changed_paths", return_value=["README.md"]) as run:
                release.preview()
                self.assertIn("base...head", run.call_args.args)
            self.assertIn("**skip**", summary.read_text())

    def test_non_ascii_docs_are_not_a_release(self):
        with tempfile.TemporaryDirectory() as folder:
            def git(*args):
                return release.run("git", "-C", folder, *args)
            git("init", "-q")
            empty = git("write-tree")
            path = Path(folder) / "docs" / "café.md"
            path.parent.mkdir()
            path.write_text("example")
            git("add", "docs")
            changed = git("write-tree")
            paths = release.changed_paths(empty, changed, cwd=folder)
            self.assertEqual(paths, ["docs/café.md"])
            self.assertEqual(release.change_level([], paths), "skip")

    def test_merged_commit_retry_and_out_of_order(self):
        merged = [{"merged_at": "now", "base": {"ref": "main"}, "labels": [], "merge_commit_sha": "new"}]
        tags = {"v0.3.9": "old", "v0.3.10": "latest"}
        def select(pulls, files):
            return release.select_tag("new", {"latest"}, pulls, tags, files)
        self.assertEqual(select(merged, ["README.md"]), "")
        self.assertEqual(select(merged, ["code.py"]), "v0.3.11")
        with self.assertRaises(ValueError):
            select([], ["code.py"])
        tags["v0.4.0"] = "future"
        with self.assertRaises(ValueError):
            select(merged, ["code.py"])
        tags["v0.3.11"] = "new"
        self.assertEqual(select([], []), "v0.3.11")

    def test_incomplete_or_tampered_pypi_files(self):
        names = sorted(name for name in release.assets("v1.2.3") if not name.endswith(".zip"))
        manifest = "".join(f"abc  {name}\n" for name in names)
        files = [{"filename": name, "digests": {"sha256": "abc"}} for name in names]
        self.assertTrue(verify("1.2.3", manifest, files))
        response = io.StringIO(json.dumps({"urls": files}))
        with patch("tools.verify_pypi.urlopen", side_effect=[TimeoutError(), response]), patch("time.sleep"):
            wait_for_files("1.2.3", manifest)
        with patch("tools.verify_pypi.urlopen", side_effect=TimeoutError()), patch("time.sleep"):
            with self.assertRaises(SystemExit):
                wait_for_files("1.2.3", manifest)
        self.assertFalse(verify("1.2.3", manifest, files[:1]))
        with self.assertRaises(ValueError):
            verify("1.2.3", "", files)
        files[0]["digests"]["sha256"] = "bad"
        with self.assertRaises(ValueError):
            verify("1.2.3", manifest, files)

    def test_asset_set_and_hashes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with self.assertRaises(ValueError):
                release.assemble(root, "v1.2.3")
            for name in release.assets("v1.2.3"):
                if not name.endswith("skill.zip"):
                    (root / name).write_bytes(b"fixture")
            release.assemble(root, "v1.2.3")
            self.assertEqual(len((root / "SHA256SUMS").read_text().splitlines()), 6)

    @patch.dict("os.environ", {"GITHUB_SHA": "new", "BEFORE": "old", "GITHUB_REPOSITORY": "example/repo"})
    @patch.object(release, "run")
    def test_plan_from_merged_labels(self, run):
        pulls = [{"merged_at": "now", "base": {"ref": "main"}, "merge_commit_sha": "new",
                  "labels": [{"name": "release:minor"}]}]
        run.side_effect = [json.dumps(pulls), "v1.2.3", "old", "old"]
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "output"
            with patch.dict("os.environ", {"GITHUB_OUTPUT": str(output)}), patch.object(
                    release, "changed_paths", return_value=["file.py"]):
                release.plan()
            self.assertEqual(output.read_text(), "tag=v1.3.0\nversion=1.3.0\n")

    @patch.dict("os.environ", {"GITHUB_SHA": "new"})
    @patch.object(release, "run")
    def test_draft_retry_and_digest_mismatch(self, run):
        tag = "v1.2.3"
        draft = {"draft": True, "tag_name": tag, "target_commitish": "new"}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in release.assets(tag):
                (root / name).write_bytes(b"fixture")
            run.side_effect = ["[]", "v1.2.2", "v1.2.2", "", "", '{"assets": []}']
            with self.assertRaisesRegex(ValueError, "checksums"):
                release.release(tag, root)
            self.assertFalse(any("edit" in item.args for item in run.call_args_list))
            remote = [{"name": name, "digest": "sha256:" + digest}
                      for name, digest in release.hashes(root).items()]
            (root / "SHA256SUMS").unlink()
            run.side_effect = [json.dumps([[draft]]), "v1.2.2", "v1.2.2", "", json.dumps({"assets": remote}), ""]
            release.release(tag, root)
            self.assertIn("--draft=false", run.call_args.args)
            (root / "SHA256SUMS").unlink()
            draft["target_commitish"] = "other"
            run.side_effect = [json.dumps([[draft]]), "", ""]
            with self.assertRaisesRegex(ValueError, "different commit"):
                release.release(tag, root)

    @patch.dict("os.environ", {"GITHUB_SHA": "old"})
    @patch.object(release, "assemble")
    @patch.object(release, "run")
    def test_failed_job_retry_cannot_roll_back_latest(self, run, assemble):
        draft = {"draft": True, "tag_name": "v0.3.1", "target_commitish": "old"}
        for releases in ([], [draft]):
            run.side_effect = [json.dumps([releases]), "v0.3.0\nv0.4.0", "v0.3.0\nv0.4.0"]
            with self.assertRaisesRegex(ValueError, "Stale plan"):
                release.release("v0.3.1")
        run.side_effect = ["[]", "v0.3.0\nv0.3.1", "v0.3.0"]
        with self.assertRaisesRegex(ValueError, "Stale plan"):
            release.release("v0.4.0")
        self.assertFalse(any("release" in item.args for item in run.call_args_list))

    @patch.dict("os.environ", {"GITHUB_SHA": "new"})
    @patch.object(release, "assemble")
    @patch.object(release, "run")
    def test_published_release_never_reuploaded(self, run, assemble):
        previous = json.dumps([[{"tag_name": "v1.2.3", "draft": False}]])
        run.side_effect = [previous, "new", previous, "other"]
        release.release("v1.2.3")
        with self.assertRaises(ValueError):
            release.release("v1.2.3")
        self.assertEqual(run.call_count, 4)
