import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HUB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HUB / "tools"))

import sync  # noqa: E402

# Stands in for a formatter: notes its arguments, then puts a marker line at the end of the file.
FORMATTER = """#!/bin/sh
echo "$PWD: $0 $*" >> "$FORMATTER_LOG"
for file; do :; done
echo "# formatted" >> "$file"
"""


class AfterEditTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.repo = self.root / "repo"
        house = self.repo / ".house"
        house.mkdir(parents=True)
        for script in ("after_edit.py", "style_check.py"):
            shutil.copy(HUB / "tools" / script, house / script)
        (house / "ruff.toml").write_text("")
        self.write_lock()
        (self.repo / "old.py").write_text("n = 1\n")
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "test@example.com")
        self.git("config", "user.name", "test")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "base")
        self.log = self.root / "formatter.log"

    def tearDown(self):
        self.temp.cleanup()

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True)

    def write_lock(self, **settings):
        (self.repo / ".house" / "lock.json").write_text(json.dumps(settings))

    def install(self, path, script=FORMATTER):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(script)
        path.chmod(0o755)

    def edit(self, path, contents):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents)
        return self.run_hook(json.dumps({"tool_input": {"file_path": str(path)}}))

    def run_hook(self, event):
        # Only these three on the PATH, so no formatter from this machine runs.
        tools = self.root / "tools"
        tools.mkdir(exist_ok=True)
        for tool in ("git", "sh", "python3"):
            if not (tools / tool).exists():
                (tools / tool).symlink_to(shutil.which(tool))
        env = os.environ | {"PATH": str(tools), "FORMATTER_LOG": str(self.log), "CLAUDE_PROJECT_DIR": str(self.repo)}
        return subprocess.run(
            ["sh", "-c", sync.EDIT_HOOK["hooks"][0]["command"]],
            input=event,
            capture_output=True,
            text=True,
            env=env,
            cwd=self.root,
        )

    def test_a_python_file_is_formatted_with_the_repo_ruff(self):
        self.install(self.repo / ".venv" / "bin" / "ruff")
        result = self.edit(self.repo / "new.py", "total = 1\n")
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertEqual((self.repo / "new.py").read_text(), "total = 1\n# formatted\n")
        self.assertIn(".venv/bin/ruff format --quiet --force-exclude", self.log.read_text())

    def test_a_script_uses_the_prettier_a_folder_down_when_the_repo_has_its_settings(self):
        self.install(self.repo / "web" / "node_modules" / ".bin" / "prettier")
        self.edit(self.repo / "web" / "src" / "site.css", "p {}\n")
        self.assertFalse(self.log.exists())
        (self.repo / ".prettierrc.json").write_text("{}")
        self.edit(self.repo / "web" / "src" / "site.css", "p {}\n")
        self.assertIn(f"{self.repo}/web: {self.repo}/web/node_modules/.bin/prettier --write", self.log.read_text())

    def test_a_repo_with_no_uv_project_uses_the_ruff_its_ci_pins(self):
        self.install(self.root / "tools" / "uvx")
        self.install(self.root / "tools" / "ruff")
        workflow = self.repo / ".github" / "workflows" / "ci.yml"
        workflow.parent.mkdir(parents=True)
        workflow.write_text("run: uvx ruff@0.16.9 check\n")
        self.edit(self.repo / "new.py", "total = 1\n")
        self.assertIn("uvx ruff@0.16.9 format", self.log.read_text())

    def test_findings_on_changed_lines_go_back_with_exit_2(self):
        result = self.edit(self.repo / "old.py", "n = 1\nq = 2\n")
        self.assertEqual(result.returncode, 2)
        self.assertIn("old.py:2: one-letter name `q`", result.stderr)
        self.assertNotIn("old.py:1", result.stderr)

    def test_a_file_that_does_not_parse_yet_never_blocks(self):
        result = self.edit(self.repo / "new.py", "def (\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("could not", result.stderr)

    def test_a_failed_formatter_is_reported_and_the_check_still_runs(self):
        self.install(self.repo / ".venv" / "bin" / "ruff", "#!/bin/sh\necho broken >&2\nexit 2\n")
        self.assertEqual(self.edit(self.repo / "new.py", "total = 1\n").returncode, 1)
        result = self.edit(self.repo / "new.py", "q = 1\n")
        self.assertEqual(result.returncode, 2)
        self.assertIn("broken", result.stderr)
        self.assertIn("`q`", result.stderr)

    def test_the_repo_own_check_runs_too(self):
        own = self.root / "own check.sh"
        self.write_lock(style_check=f"'{own}' --strict")
        cases = [
            ("echo all clean", 0, ""),
            ("echo Installed 5 packages >&2", 0, ""),
            ("echo $* is nested; echo Installed >&2; exit 1", 2, "--strict new.js is nested\nInstalled"),
            ("echo no parser >&2; exit 2", 1, "no parser"),
        ]
        for script, status, message in cases:
            with self.subTest(script=script):
                self.install(own, f"#!/bin/sh\n{script}\n")
                result = self.edit(self.repo / "new.js", "const total = 1;\n")
                self.assertEqual((result.returncode, result.stderr.strip()), (status, message))
        self.install(own, "#!/bin/sh\nexit 1\n")
        self.assertEqual(self.edit(self.repo / "App.java", "class App {}\n").returncode, 2)

    def test_it_leaves_nothing_behind_in_the_house_folder(self):
        self.edit(self.repo / "new.py", "total = 1\n")
        self.assertFalse((self.repo / ".house" / "__pycache__").exists())

    def test_a_worktree_of_the_repo_is_checked_and_another_repo_is_not(self):
        self.git("worktree", "add", "-q", str(self.root / "beside"), "-b", "side")
        self.assertEqual(self.edit(self.root / "beside" / "new.py", "q = 1\n").returncode, 2)
        other = self.root / "other"
        subprocess.run(["git", "init", "-q", str(other)], check=True)
        self.assertEqual(self.edit(other / "new.py", "q = 1\n").returncode, 0)
        self.assertEqual(self.edit(self.root / "loose.py", "q = 1\n").returncode, 0)

    def test_house_files_fixtures_excluded_paths_and_empty_events_are_left_alone(self):
        self.install(self.repo / ".venv" / "bin" / "ruff")
        self.write_lock(style={"exclude": ["spike/"]})
        for path in (".house/verify.py", "tests/fixtures/shop.py", "spike/trial.py"):
            with self.subTest(path=path):
                self.assertEqual(self.edit(self.repo / path, "q = 1\n").returncode, 0)
        for event in ("", "[]", "{}", json.dumps({"tool_input": {"file_path": str(self.repo / "gone.py")}})):
            with self.subTest(event=event):
                self.assertEqual(self.run_hook(event).returncode, 0)
        self.assertFalse(self.log.exists())


if __name__ == "__main__":
    unittest.main()
