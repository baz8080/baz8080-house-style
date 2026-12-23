"""Claude Code's edit hook: format the file Claude edited, then check the lines it changed.

Runs from .claude/settings.json after each Edit or Write, with the event as JSON on stdin. Findings
go to stderr with exit 2, which hands them back to Claude to fix in the same turn. When the file
could not be formatted or checked it exits 1, which shows why and never blocks the edit. Copied here
from the house-style repo, which is where any change to it is made.
"""

import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

HOUSE = Path(__file__).resolve().parent
PRETTIER_SUFFIXES = (".js", ".mjs", ".cjs", ".jsx", ".ts", ".mts", ".cts", ".tsx", ".css")
TIMEOUT_SECONDS = 60


class Outcome(NamedTuple):
    status: int
    stdout: str
    stderr: str

    @property
    def message(self):
        return self.stderr or self.stdout


def run(command, cwd):
    # Node's own warnings would read as findings.
    env = {**os.environ, "NODE_NO_WARNINGS": "1"}
    try:
        done = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, timeout=TIMEOUT_SECONDS)
    except (OSError, subprocess.TimeoutExpired) as error:
        return Outcome(127, "", f"{command[0]}: {error}")
    return Outcome(done.returncode, done.stdout.strip(), done.stderr.strip())


def edited_file():
    """The file the event names, or None when it names none or the file is gone."""
    try:
        path = Path(json.load(sys.stdin)["tool_input"]["file_path"]).resolve()
    except (ValueError, KeyError, TypeError):
        return None
    return path if path.is_file() else None


def git_folders(folder):
    """A checkout's shared .git folder and its top folder, or None outside git."""
    command = ["git", "rev-parse", "--path-format=absolute", "--git-common-dir", "--show-toplevel"]
    done = subprocess.run(command, cwd=folder, capture_output=True, text=True)
    return done.stdout.splitlines() if done.returncode == 0 else None


def checkout_of(path):
    """The top of the checkout holding path, when it is this repo or a worktree of it."""
    here, there = git_folders(HOUSE), git_folders(path.parent)
    if here is None or there is None:
        return None
    (our_git, _), (their_git, top) = here, there
    return Path(top).resolve() if our_git == their_git else None


def ruff_command(top):
    installed = top / ".venv" / "bin" / "ruff"
    if installed.exists():
        return [str(installed)]
    if shutil.which("ruff"):
        return ["ruff"]
    return ["uvx", "ruff"] if shutil.which("uvx") else None


def prettier_command(top, path):
    """The nearest installed Prettier, as a repo may keep its package.json a folder down."""
    for folder in path.parents:
        installed = folder / "node_modules" / ".bin" / "prettier"
        if installed.exists():
            return [str(installed)]
        if folder == top:
            return None
    return None


def format_command(top, path):
    """The command that formats path in place, or None when the repo has no formatter for it here."""
    formatter, options = None, []
    if path.suffix == ".py" and (top / ".house" / "ruff.toml").exists():
        formatter, options = ruff_command(top), ["format", "--quiet", "--force-exclude"]
    elif path.suffix in PRETTIER_SUFFIXES and (top / ".prettierrc.json").exists():
        formatter, options = prettier_command(top, path), ["--write", "--log-level", "warn"]
    elif path.suffix in (".kt", ".kts") and shutil.which("ktlint"):
        # The Gradle plugin formats the whole project, too slow for every edit.
        formatter, options = ["ktlint"], ["--format", "--log-level=error"]
    return [*formatter, *options, str(path)] if formatter else None


def check_commands(top):
    """The shared style check, then the repo's own where the list of repos names one."""
    # The repo's Python may be newer than the system one, which then can't parse its code.
    python = top / ".venv" / "bin" / "python"
    commands = [[str(python) if python.exists() else sys.executable, str(top / ".house" / "style_check.py")]]
    own = json.loads((top / ".house" / "lock.json").read_text()).get("style_check")
    return commands + ([shlex.split(own)] if own else [])


def main():
    path = edited_file()
    top = checkout_of(path) if path else None
    if top is None or ".house" in path.relative_to(top).parts:
        return 0
    findings, trouble = [], []
    formatting = format_command(top, path)
    if formatting:
        formatted = run(formatting, top)
        if formatted.status != 0:
            trouble.append(formatted.message)
    for command in check_commands(top):
        checked = run([*command, str(path.relative_to(top))], top)
        if checked.status == 1:
            findings.append(checked.message)
        elif checked.status == 0 and checked.stderr:
            # A repo's own check may pass with a note, such as a function that has grown long.
            findings.append(checked.stderr)
        elif checked.status != 0:
            trouble.append(checked.message)
    print("\n".join(findings + trouble), file=sys.stderr, end="\n" if findings or trouble else "")
    if findings:
        return 2
    return 1 if trouble else 0


if __name__ == "__main__":
    sys.exit(main())
