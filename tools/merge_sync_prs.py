"""Merge the open sync PR in each repo of repos.toml, where its checks have passed.

    python3 tools/merge_sync_prs.py --repos repos.toml

Needs gh, and a token in GH_TOKEN that can merge in those repos. Prints a line for each sync PR and
exits 1 if any is still open at the end.
"""

import argparse
import json
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sync import OWNER, github_name, load_repos

SYNC_BRANCH = "house-style/sync"
# GitHub calls a PR clean until its first check has started, so one pushed just now could merge unchecked.
TIME_FOR_CHECKS_TO_START = timedelta(minutes=2)
STATE_TRIES = 5
STATE_WAIT_SECONDS = 3
REASON_BY_STATE = {
    "dirty": "it has a merge conflict",
    "draft": "it's a draft",
    "unknown": "GitHub hasn't worked out whether it can merge, so try again",
}


def github_api(*arguments):
    result = subprocess.run(["gh", "api", *arguments], capture_output=True, text=True, timeout=60)
    if result.returncode:
        raise RuntimeError(result.stderr.strip())
    return json.loads(result.stdout)


def open_sync_pr_numbers(repo):
    pulls = github_api(f"repos/{repo}/pulls?state=open&head={OWNER}:{SYNC_BRANCH}")
    return [pull["number"] for pull in pulls]


def read_pull(repo, number):
    """The PR, asked for again while GitHub works out whether it can merge."""
    for _ in range(STATE_TRIES):
        pull = github_api(f"repos/{repo}/pulls/{number}")
        if pull["mergeable_state"] != "unknown":
            break
        time.sleep(STATE_WAIT_SECONDS)
    return pull


def reason_to_skip(repo, pull, now):
    """Why this PR can't merge yet, or None if it can."""
    state = pull["mergeable_state"]
    if state != "clean":
        return REASON_BY_STATE.get(state, "its checks failed or are still running")
    commit = github_api(f"repos/{repo}/commits/{pull['head']['sha']}")
    pushed_at = datetime.fromisoformat(commit["commit"]["committer"]["date"])
    if now - pushed_at < TIME_FOR_CHECKS_TO_START:
        return "it was pushed just now and its checks may not have started"
    return None


def merge(repo, pull):
    # With the sha, GitHub refuses the merge if the branch has moved since its checks were read.
    github_api(
        "-X",
        "PUT",
        f"repos/{repo}/pulls/{pull['number']}/merge",
        "-f",
        "merge_method=merge",
        "-f",
        f"sha={pull['head']['sha']}",
    )


def merge_sync_prs(repo, now):
    """Merge this repo's sync PR if it can be, and say what happened. True if none is left open."""
    all_merged = True
    for number in open_sync_pr_numbers(repo):
        pull = read_pull(repo, number)
        reason = reason_to_skip(repo, pull, now)
        if reason:
            all_merged = False
            print(f"- Not merged: {pull['html_url']} ({reason})")
        else:
            merge(repo, pull)
            print(f"- Merged: {pull['html_url']}")
    return all_merged


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repos", type=Path, required=True, help="the repos.toml to read")
    args = parser.parse_args()

    now = datetime.now(UTC)
    all_merged = True
    for name, settings in load_repos(args.repos).items():
        repo = github_name(name, settings)
        try:
            all_merged = merge_sync_prs(repo, now) and all_merged
        except (RuntimeError, subprocess.TimeoutExpired) as error:
            # One repo's error must not stop the rest from merging.
            all_merged = False
            print(f"- Failed: {repo} ({error})")
    return 0 if all_merged else 1


if __name__ == "__main__":
    sys.exit(main())
