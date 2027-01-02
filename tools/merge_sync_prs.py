"""Merge the open sync PR in each repo of repos.toml, if its checks have passed.

    python3 tools/merge_sync_prs.py --repos repos.toml

Needs gh, and a token in GH_TOKEN that can merge in those repos and read their Actions runs. Prints a
line for each sync PR. Exits 1 if any are still open at the end. Running it again is the retry.
"""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

from sync import HOUSE_WORKFLOW, OWNER, load_repos, owner_and_repo

# Also written in open-sync-pr.sh; a test holds the two together.
SYNC_BRANCH = "house-style/sync"
MERGE_STATE_TRIES = 5
MERGE_STATE_WAIT_SECONDS = 3
PROBLEM_BY_MERGE_STATE = {
    "unstable": "its checks failed or are still running",
    "blocked": "its checks failed or are still running, or it needs a review",
    "behind": "its branch is behind main",
    "dirty": "it has a merge conflict",
    "draft": "it's a draft",
    "unknown": "GitHub is still checking for conflicts. Try again in a minute",
}


def github_api(*arguments):
    result = subprocess.run(["gh", "api", *arguments], capture_output=True, text=True, timeout=15)
    if result.returncode:
        raise RuntimeError(result.stderr.strip())
    return json.loads(result.stdout)


def open_sync_pr_number(repo):
    """The repo's open sync PR, or None. GitHub allows one open PR for a branch."""
    # The owner keeps out a PR from someone's fork whose branch has the same name.
    pulls = github_api(f"repos/{repo}/pulls?state=open&head={OWNER}:{SYNC_BRANCH}")
    return pulls[0]["number"] if pulls else None


def read_pull(repo, number):
    """Fetch the PR, and try again until GitHub knows whether it can merge."""
    pull = github_api(f"repos/{repo}/pulls/{number}")
    for _ in range(MERGE_STATE_TRIES - 1):
        if pull["mergeable_state"] != "unknown":
            break
        time.sleep(MERGE_STATE_WAIT_SECONDS)
        pull = github_api(f"repos/{repo}/pulls/{number}")
    return pull


def has_passed_house_check(repo, commit):
    runs = github_api(f"repos/{repo}/actions/runs?head_sha={commit}&per_page=100")["workflow_runs"]
    return any(run["path"] == HOUSE_WORKFLOW and run["conclusion"] == "success" for run in runs)


def any_merge_problem(repo, pull):
    """Why this PR can't merge yet, or None if it can."""
    state = pull["mergeable_state"]
    if state != "clean":
        return PROBLEM_BY_MERGE_STATE.get(state, f"GitHub says it's {state}")
    # GitHub also calls a PR clean when no check has run on it.
    if not has_passed_house_check(repo, pull["head"]["sha"]):
        return "its house check hasn't passed yet"
    return None


def merge_pull(repo, pull):
    # Naming the commit makes GitHub refuse the merge if someone has pushed since the checks were read.
    commit = f"sha={pull['head']['sha']}"
    path = f"repos/{repo}/pulls/{pull['number']}/merge"
    github_api("-X", "PUT", path, "-f", "merge_method=merge", "-f", commit)


def merge_and_report(repo):
    """Merge the repo's sync PR if it's ready, and print what happened. True if none is still open."""
    number = open_sync_pr_number(repo)
    if number is None:
        return True
    pull = read_pull(repo, number)
    problem = any_merge_problem(repo, pull)
    if problem:
        print(f"- Not merged: {pull['html_url']} ({problem})")
        return False
    merge_pull(repo, pull)
    print(f"- Merged: {pull['html_url']}")
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repos", type=Path, required=True, help="the repos.toml to read")
    args = parser.parse_args()

    any_still_open = False
    for listed_name, settings in load_repos(args.repos).items():
        repo = owner_and_repo(listed_name, settings)
        try:
            if not merge_and_report(repo):
                any_still_open = True
        # An error in one repo mustn't stop the others. A reply that isn't JSON is a ValueError.
        except (RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
            any_still_open = True
            print(f"- Failed: {repo} ({error})")
    return 1 if any_still_open else 0


if __name__ == "__main__":
    sys.exit(main())
