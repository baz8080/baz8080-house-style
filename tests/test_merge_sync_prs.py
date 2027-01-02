import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

HUB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HUB / "tools"))

import merge_sync_prs  # noqa: E402

REPOS_TOML = """
[repos.boats]
languages = ["python"]

[repos.trains]
github = "Trains"
languages = ["python"]
"""


class FakeGitHub:
    """Answers the script's gh calls for repos that each have one open sync PR, or none."""

    def __init__(self):
        self.states_by_repo = {}
        self.pushed_at = datetime.now(UTC) - timedelta(hours=1)
        self.merge_error = ""
        self.merged = []

    def run(self, command, **_):
        self.arguments = command[2:]
        path = next(argument for argument in self.arguments if argument.startswith("repos/"))
        repo = "/".join(path.split("/")[1:3])
        if path.endswith("/merge"):
            return self.merge(repo)
        if "/commits/" in path:
            pushed_at = self.pushed_at.strftime("%Y-%m-%dT%H:%M:%SZ")
            return self.reply({"commit": {"committer": {"date": pushed_at}}})
        if "?" in path:
            return self.reply([{"number": 7}] if repo in self.states_by_repo else [])
        states = self.states_by_repo[repo]
        state = states.pop(0) if len(states) > 1 else states[0]
        url = f"https://github.com/{repo}/pull/7"
        return self.reply({"number": 7, "html_url": url, "mergeable_state": state, "head": {"sha": "abc"}})

    def merge(self, repo):
        if self.merge_error:
            return subprocess.CompletedProcess([], 1, "", self.merge_error)
        self.merged.append((repo, self.arguments[-1]))
        return self.reply({"merged": True})

    def reply(self, value):
        return subprocess.CompletedProcess([], 0, json.dumps(value), "")


class MergeSyncPrsTest(unittest.TestCase):
    def setUp(self):
        self.github = FakeGitHub()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repos_path = Path(temp.name) / "repos.toml"
        self.repos_path.write_text(REPOS_TOML)

    def run_script(self):
        output = io.StringIO()
        with (
            mock.patch.object(merge_sync_prs.subprocess, "run", self.github.run),
            mock.patch.object(merge_sync_prs.time, "sleep"),
            mock.patch.object(sys, "argv", ["merge_sync_prs.py", "--repos", str(self.repos_path)]),
            contextlib.redirect_stdout(output),
        ):
            return merge_sync_prs.main(), output.getvalue()

    def test_merges_each_passing_pr_at_the_commit_it_read(self):
        self.github.states_by_repo = {"baz8080/boats": ["clean"], "baz8080/Trains": ["clean"]}
        exit_code, _ = self.run_script()
        self.assertEqual(self.github.merged, [("baz8080/boats", "sha=abc"), ("baz8080/Trains", "sha=abc")])
        self.assertEqual(exit_code, 0)

    def test_repos_with_no_sync_pr_are_fine(self):
        self.assertEqual(self.run_script(), (0, ""))

    def test_leaves_a_pr_whose_checks_have_not_passed_and_merges_the_rest(self):
        self.github.states_by_repo = {"baz8080/boats": ["unstable"], "baz8080/Trains": ["clean"]}
        exit_code, output = self.run_script()
        self.assertEqual(self.github.merged, [("baz8080/Trains", "sha=abc")])
        self.assertIn("boats/pull/7 (its checks failed or are still running)", output)
        self.assertEqual(exit_code, 1)

    def test_leaves_a_pr_pushed_too_recently_for_its_checks_to_show(self):
        self.github.states_by_repo = {"baz8080/boats": ["clean"]}
        self.github.pushed_at = datetime.now(UTC)
        exit_code, _ = self.run_script()
        self.assertEqual(self.github.merged, [])
        self.assertEqual(exit_code, 1)

    def test_asks_again_while_github_works_out_the_state(self):
        self.github.states_by_repo = {"baz8080/boats": ["unknown", "unknown", "clean"]}
        self.assertEqual(self.run_script()[0], 0)

    def test_gives_up_when_the_state_stays_unknown(self):
        self.github.states_by_repo = {"baz8080/boats": ["unknown"]}
        exit_code, output = self.run_script()
        self.assertEqual(self.github.merged, [])
        self.assertIn("try again", output)
        self.assertEqual(exit_code, 1)

    def test_a_refused_merge_is_reported(self):
        self.github.states_by_repo = {"baz8080/boats": ["clean"], "baz8080/Trains": ["clean"]}
        self.github.merge_error = "Head branch was modified"
        exit_code, output = self.run_script()
        self.assertEqual(output.count("Failed:"), 2)
        self.assertIn("Head branch was modified", output)
        self.assertEqual(exit_code, 1)


if __name__ == "__main__":
    unittest.main()
