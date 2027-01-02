import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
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
HOUSE_PASSED = {"path": ".github/workflows/house.yml", "conclusion": "success"}


def reply(value):
    return subprocess.CompletedProcess([], 0, json.dumps(value), "")


class FakeGitHub:
    """Answers the script's gh calls for repos that each have one open sync PR, or none."""

    def __init__(self):
        self.states_by_repo = {}
        self.runs = [HOUSE_PASSED]
        self.merge_error = ""
        self.merges = []

    def run(self, command, **_):
        arguments = command[2:]
        path = next(argument for argument in arguments if argument.startswith("repos/"))
        repo = "/".join(path.split("/")[1:3])
        endpoint = path.removeprefix(f"repos/{repo}/")
        if endpoint == "pulls?state=open&head=baz8080:house-style/sync":
            return reply([{"number": 7}] if repo in self.states_by_repo else [])
        if endpoint == "pulls/7":
            return reply(self.pull(repo))
        if endpoint == "actions/runs?head_sha=abc&per_page=100":
            return reply({"workflow_runs": self.runs})
        if endpoint == "pulls/7/merge" and "sha=abc" in arguments:
            return self.merge_reply(repo)
        raise AssertionError(f"unexpected call: {arguments}")

    def pull(self, repo):
        states = self.states_by_repo[repo]
        # The last state repeats however often it's asked for.
        state = states.pop(0) if len(states) > 1 else states[0]
        url = f"https://github.com/{repo}/pull/7"
        return {"number": 7, "html_url": url, "mergeable_state": state, "head": {"sha": "abc"}}

    def merge_reply(self, repo):
        if self.merge_error:
            return subprocess.CompletedProcess([], 1, "", self.merge_error)
        self.merges.append(repo)
        return reply({"merged": True})


class MergeSyncPrsTest(unittest.TestCase):
    def setUp(self):
        self.github = FakeGitHub()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repos_path = Path(temp.name) / "repos.toml"
        self.repos_path.write_text(REPOS_TOML)

    def run_script(self, answer=None):
        output = io.StringIO()
        with (
            mock.patch.object(merge_sync_prs.subprocess, "run", answer or self.github.run),
            mock.patch.object(merge_sync_prs.time, "sleep"),
            mock.patch.object(sys, "argv", ["merge_sync_prs.py", "--repos", str(self.repos_path)]),
            contextlib.redirect_stdout(output),
        ):
            return merge_sync_prs.main(), output.getvalue()

    def assert_left_open(self, reason):
        exit_code, output = self.run_script()
        self.assertEqual(self.github.merges, [])
        self.assertIn(f"Not merged: https://github.com/baz8080/boats/pull/7 ({reason})", output)
        self.assertEqual(exit_code, 1)

    def test_merges_each_passing_pr(self):
        self.github.states_by_repo = {"baz8080/boats": ["clean"], "baz8080/Trains": ["clean"]}
        exit_code, _ = self.run_script()
        self.assertEqual(self.github.merges, ["baz8080/boats", "baz8080/Trains"])
        self.assertEqual(exit_code, 0)

    def test_repos_with_no_sync_pr_are_fine(self):
        self.assertEqual(self.run_script(), (0, ""))

    def test_one_failing_pr_does_not_stop_the_rest(self):
        self.github.states_by_repo = {"baz8080/boats": ["unstable"], "baz8080/Trains": ["clean"]}
        exit_code, output = self.run_script()
        self.assertEqual(self.github.merges, ["baz8080/Trains"])
        self.assertIn("boats/pull/7 (its checks failed or are still running)", output)
        self.assertEqual(exit_code, 1)

    def test_leaves_a_pr_with_a_conflict(self):
        self.github.states_by_repo = {"baz8080/boats": ["dirty"]}
        self.assert_left_open("it has a merge conflict")

    def test_leaves_a_clean_pr_that_no_check_has_run_on(self):
        self.github.states_by_repo = {"baz8080/boats": ["clean"]}
        self.github.runs = []
        self.assert_left_open("its house check hasn't passed yet")

    def test_a_check_skipped_on_a_draft_does_not_count(self):
        self.github.states_by_repo = {"baz8080/boats": ["clean"]}
        self.github.runs = [HOUSE_PASSED | {"conclusion": "skipped"}]
        self.assert_left_open("its house check hasn't passed yet")

    def test_asks_again_while_github_checks_for_conflicts(self):
        self.github.states_by_repo = {"baz8080/boats": ["unknown", "unknown", "clean"]}
        self.assertEqual(self.run_script()[0], 0)
        self.assertEqual(self.github.merges, ["baz8080/boats"])

    def test_gives_up_when_the_state_stays_unknown(self):
        self.github.states_by_repo = {"baz8080/boats": ["unknown"]}
        self.assert_left_open("GitHub is still checking for conflicts. Try again in a minute")

    def test_a_refused_merge_is_reported_for_each_repo(self):
        self.github.states_by_repo = {"baz8080/boats": ["clean"], "baz8080/Trains": ["clean"]}
        self.github.merge_error = "Head branch was modified"
        exit_code, output = self.run_script()
        self.assertEqual(output.count("Failed: "), 2)
        self.assertIn("Head branch was modified", output)
        self.assertEqual(exit_code, 1)

    def test_a_timeout_or_a_reply_that_is_not_json_does_not_stop_the_rest(self):
        timeout = subprocess.TimeoutExpired("gh", 15)
        html_page = subprocess.CompletedProcess([], 0, "<html>", "")
        exit_code, output = self.run_script(mock.Mock(side_effect=[timeout, html_page]))
        self.assertEqual(output.count("Failed: "), 2)
        self.assertEqual(exit_code, 1)

    def test_looks_for_the_branch_the_sync_pushes(self):
        script = (HUB / "tools" / "open-sync-pr.sh").read_text()
        self.assertIn(f'branch="{merge_sync_prs.SYNC_BRANCH}"', script)


if __name__ == "__main__":
    unittest.main()
