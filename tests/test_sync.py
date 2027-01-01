import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HUB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HUB / "tools"))

import sync  # noqa: E402

PYTHON_REPO = {"languages": ["python", "html-css"], "style_check": "uv run check"}
JS_REPO = {
    "languages": ["javascript"],
    "style_check": "npm run lint",
    "prettier": {"quoteProps": "preserve"},
}
GOOD_PR_BODY = """Fixes the thing.

## New words
None

## Review summary
- **First review:** medium, a normal change.
- **Second review:** low on the fixes.
- **Further reviews:** not recommended.
- **Simplify:** nothing to fix.
- **Cold read:** nothing stopped it.

## Where to look
**Read closely** (about 10 of 40 changed lines)
- [site.py:10-20](https://github.com/acme/demo/blob/0a1b2c3/site.py#L10-L20) `is_late`: the new threshold.
- [limits.py:7](https://github.com/acme/demo/blob/0a1b2c3/limits.py#L7): the one number that changed.
- `docs/guide.md`, the part on late trains: no lines to point at.

**Skim**
- site.py:30 and [tests/test_site.py](https://github.com/acme/demo/blob/0a1b2c3/tests/test_site.py#L5): tested.
"""


def write_pyproject(target, ruff_section):
    (target / "pyproject.toml").write_text(f'[project]\nname = "demo"\n\n{ruff_section}')


def verify_marker():
    """The marker as open-sync-pr.sh writes it, so the two can't drift apart unnoticed."""
    script = (HUB / "tools" / "open-sync-pr.sh").read_text()
    return next(line for line in script.splitlines() if line.startswith("<!-- house-style:"))


def run_verify(target, *args, env=None):
    """Run verify.py with the PR settings given in env and none inherited from this shell."""
    inherited = {key: value for key, value in os.environ.items() if not key.startswith("PR_")}
    env = inherited | (env or {})
    return subprocess.run(
        [sys.executable, str(target / ".house" / "verify.py"), *args],
        capture_output=True,
        text=True,
        env=env,
    )


class SyncTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.target = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def sync(self, settings, name="demo"):
        writes, deletes = sync.plan_changes(name, settings, self.target, "abc1234")
        sync.apply_changes(self.target, writes, deletes)
        return writes, deletes

    def test_python_repo_gets_its_pages_and_ruff_but_not_prettier(self):
        self.sync(PYTHON_REPO)
        self.assertTrue((self.target / ".house/style/python.md").exists())
        self.assertTrue((self.target / ".house/style/html-css.md").exists())
        self.assertTrue((self.target / ".house/ruff.toml").exists())
        self.assertFalse((self.target / ".house/style/kotlin.md").exists())
        self.assertFalse((self.target / ".prettierrc.json").exists())
        self.assertTrue((self.target / ".claude/skills/finish-pr/SKILL.md").exists())

    def test_java_repo_gets_the_java_page_and_its_import(self):
        self.sync({"languages": ["java", "html-css"]})
        self.assertTrue((self.target / ".house/style/java.md").exists())
        self.assertIn("@style/java.md", (self.target / ".house/CLAUDE.md").read_text())
        self.assertFalse((self.target / ".house/ruff.toml").exists())

    def test_house_claude_md_imports_only_the_repo_languages(self):
        self.sync(PYTHON_REPO)
        house_claude = (self.target / ".house/CLAUDE.md").read_text()
        self.assertIn("@style/python.md", house_claude)
        self.assertIn("@workflow/pull-requests.md", house_claude)
        self.assertIn("@workflow/records.md", house_claude)
        self.assertIn("@workflow/sessions.md", house_claude)
        self.assertTrue((self.target / ".house/workflow/sessions.md").exists())
        self.assertNotIn("@style/javascript.md", house_claude)
        self.assertIn("`uv run check`", house_claude)

    def test_chosen_pages_are_copied_and_imported(self):
        self.sync(PYTHON_REPO | {"pages": ["sites"]})
        house_claude = (self.target / ".house/CLAUDE.md").read_text()
        self.assertIn("@style/sites.md", house_claude)
        self.assertNotIn("@style/models.md", house_claude)

    def test_a_file_the_hub_stopped_sending_is_deleted(self):
        self.sync(PYTHON_REPO | {"pages": ["sites"]})
        lock_path = self.target / ".house/lock.json"
        lock = json.loads(lock_path.read_text())
        lock["files"][".house/never-link.txt"] = "old"
        lock_path.write_text(json.dumps(lock))
        (self.target / ".house/never-link.txt").write_text("millbee.com\n")
        _, deletes = self.sync(PYTHON_REPO | {"pages": ["sites"]})
        self.assertEqual([".house/never-link.txt"], deletes)

    def test_dropping_a_page_deletes_its_files(self):
        self.sync(PYTHON_REPO | {"pages": ["sites"]})
        _, deletes = self.sync(PYTHON_REPO)
        self.assertIn(".house/style/sites.md", deletes)

    def test_an_unknown_page_stops_the_sync(self):
        repos = self.target / "repos.toml"
        repos.write_text('[repos.demo]\nlanguages = ["python"]\npages = ["site"]\n')
        with self.assertRaises(SystemExit):
            sync.load_repos(repos)

    def test_a_repo_without_a_style_check_says_so(self):
        self.sync({"languages": ["python"]})
        self.assertIn("style check is `python3 .house/style_check.py`", (self.target / ".house/CLAUDE.md").read_text())

    def test_the_shared_style_check_and_its_settings_reach_the_repo(self):
        self.sync(PYTHON_REPO | {"style": {"allow": ["c"], "exclude": ["spike/"], "refuse_en_dashes": True}})
        self.assertTrue((self.target / ".house/style_check.py").exists())
        lock = json.loads((self.target / ".house/lock.json").read_text())
        self.assertEqual(
            lock["style"],
            {"allow": ["c"], "exclude": ["spike/"], "refuse_dashes": False, "refuse_en_dashes": True},
        )
        self.assertEqual(lock["style_check"], "uv run check")
        self.assertIn("python3 .house/style_check.py", (self.target / ".house/CLAUDE.md").read_text())

    def test_changing_only_the_style_settings_rewrites_the_lock(self):
        self.sync(PYTHON_REPO)
        writes, _ = self.sync(PYTHON_REPO | {"style": {"allow": ["c"]}})
        self.assertEqual(list(writes), [".house/lock.json"])

    def test_a_style_slip_in_the_repo_list_stops_the_sync(self):
        repos = self.target / "repos.toml"
        for style in (
            'allow = ["ctx"]',
            'exclude = "spike/"',
            'allow = "c"',
            'exclude = [""]',
            'skip = ["c"]',
            'refuse_dashes = "yes"',
            "refuse_en_dashes = 1",
        ):
            with self.subTest(style=style):
                repos.write_text(f'[repos.demo]\nlanguages = ["python"]\nstyle = {{ {style} }}\n')
                with self.assertRaises(SystemExit):
                    sync.load_repos(repos)

    def test_prettier_extras_are_merged_into_the_shared_config(self):
        (self.target / "package.json").write_text("{}")
        self.sync(JS_REPO)
        config = json.loads((self.target / ".prettierrc.json").read_text())
        self.assertEqual(config["printWidth"], 120)
        self.assertEqual(config["quoteProps"], "preserve")

    def test_dependabot_watches_actions_and_the_repo_package_managers(self):
        (self.target / "uv.lock").write_text("")
        self.sync(PYTHON_REPO)
        config = (self.target / ".github/dependabot.yml").read_text()
        self.assertIn("package-ecosystem: github-actions", config)
        self.assertIn('exclude-paths:\n      - ".github/workflows/house.yml"', config)
        self.assertEqual(config.count("exclude-paths"), 1)
        self.assertIn("package-ecosystem: uv", config)
        self.assertNotIn("package-ecosystem: npm", config)

    def test_dependabot_extras_come_from_the_repo_list(self):
        (self.target / "package.json").write_text("{}")
        extras = {
            "directories": [{"ecosystem": "npm", "directory": "/tools/wrangler/"}],
            "ignore": [
                {"ecosystem": "npm", "dependency-name": "@types/node", "update-types": ["version-update:semver-major"]}
            ],
        }
        self.sync({**JS_REPO, "dependabot": extras})
        config = (self.target / ".github/dependabot.yml").read_text()
        self.assertIn("package-ecosystem: npm\n    directory: /tools/wrangler\n", config)
        self.assertIn("npm-tools-wrangler-routine:", config)
        root_npm = config.split("directory: /\n")[2]
        self.assertIn(
            '- dependency-name: "@types/node"\n        update-types: ["version-update:semver-major"]', root_npm
        )
        self.assertEqual(config.count("dependency-name"), 1)

    def test_a_dependabot_slip_in_the_repo_list_stops_the_sync(self):
        slips = [
            {"ignore": [{"ecosystem": "github_actions", "dependency-name": "astral-sh/setup-uv"}]},
            {"directories": [{"ecosystem": "github-actions", "directory": "/"}]},
        ]
        for slip in slips:
            with self.subTest(slip=slip), self.assertRaises(SystemExit):
                sync.dependabot_config({"dependabot": slip}, ["github-actions"])

    def test_second_sync_changes_nothing(self):
        self.sync(PYTHON_REPO)
        writes, deletes = sync.plan_changes("demo", PYTHON_REPO, self.target, "def5678")
        self.assertEqual((writes, deletes), ({}, []))

    def test_prettier_config_only_with_a_package_json(self):
        self.sync(JS_REPO)
        self.assertTrue((self.target / ".house/style/javascript.md").exists())
        self.assertFalse((self.target / ".prettierrc.json").exists())
        (self.target / "web").mkdir()
        (self.target / "web/package.json").write_text("{}")
        self.sync(JS_REPO)
        self.assertTrue((self.target / ".prettierrc.json").exists())

    def test_dropping_a_language_deletes_its_files(self):
        (self.target / "package.json").write_text("{}")
        self.sync({**PYTHON_REPO, "languages": ["python", "javascript"]})
        self.assertTrue((self.target / ".prettierrc.json").exists())
        self.sync(PYTHON_REPO)
        self.assertFalse((self.target / ".house/style/javascript.md").exists())
        self.assertFalse((self.target / ".prettierrc.json").exists())

    def test_claude_block_goes_after_the_title_and_is_replaced_in_place(self):
        (self.target / "CLAUDE.md").write_text("# Working here\n\nRepo rules.\n")
        self.sync(PYTHON_REPO)
        claude_md = (self.target / "CLAUDE.md").read_text()
        self.assertTrue(claude_md.startswith("# Working here\n\n<!-- house-style:begin"))
        self.assertTrue(claude_md.endswith("<!-- house-style:end -->\n\nRepo rules.\n"))
        stale = claude_md.replace("@.house/CLAUDE.md", "@old/path.md")
        self.assertEqual(sync.with_claude_block(stale), claude_md)

    def test_a_missing_claude_md_gets_a_title_then_the_block(self):
        self.sync(PYTHON_REPO, name="demo")
        self.assertEqual((self.target / "CLAUDE.md").read_text(), "# demo\n\n" + sync.CLAUDE_BLOCK)

    def write_claude_settings(self, claude_settings):
        path = self.target / ".claude/settings.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(claude_settings))

    def read_claude_settings(self):
        return json.loads((self.target / ".claude/settings.json").read_text())

    def test_the_edit_hook_joins_the_repo_own_settings(self):
        fetch = {"hooks": [{"type": "command", "command": "fetch-data.sh"}]}
        guard = {"matcher": "Bash", "hooks": [{"type": "command", "command": "guard-tests.js"}]}
        own = {"permissions": {"allow": ["Bash(ls)"]}, "hooks": {"SessionStart": [fetch], "PostToolUse": [guard]}}
        self.write_claude_settings(own)
        self.sync(PYTHON_REPO)
        claude_settings = self.read_claude_settings()
        self.assertEqual(claude_settings["permissions"], own["permissions"])
        self.assertEqual(claude_settings["hooks"]["SessionStart"], [fetch])
        self.assertEqual(claude_settings["hooks"]["PostToolUse"], [guard, sync.EDIT_HOOK])
        self.assertTrue((self.target / ".house/after_edit.py").exists())

    def test_a_changed_house_hook_is_put_back_beside_the_repo_own(self):
        changed = {"type": "command", "command": "python3 .house/after_edit.py"}
        extra = {"type": "command", "command": "extra.sh"}
        self.write_claude_settings({"hooks": {"PostToolUse": [{"matcher": "Edit", "hooks": [changed, extra]}]}})
        self.sync(PYTHON_REPO)
        entries = self.read_claude_settings()["hooks"]["PostToolUse"]
        self.assertEqual(entries, [{"matcher": "Edit", "hooks": [extra]}, sync.EDIT_HOOK])

    def test_a_repo_with_its_own_edit_hook_keeps_it_until_it_is_removed(self):
        for matcher in ("Edit|Write", "*", None):
            with self.subTest(matcher=matcher):
                entry = {"hooks": [{"type": "command", "command": "format.js"}]}
                own = {"hooks": {"PostToolUse": [entry | ({"matcher": matcher} if matcher else {})]}}
                self.write_claude_settings(own)
                self.sync(PYTHON_REPO)
                self.assertEqual(self.read_claude_settings(), own)
                self.assertIsNone(json.loads((self.target / ".house/lock.json").read_text())["edit_hook"])
        self.write_claude_settings({})
        self.sync(PYTHON_REPO)
        self.assertEqual(self.read_claude_settings()["hooks"]["PostToolUse"], [sync.EDIT_HOOK])

    def test_claude_settings_that_do_not_parse_stop_the_sync(self):
        self.write_claude_settings({})
        (self.target / ".claude/settings.json").write_text("{,}")
        with self.assertRaises(SystemExit):
            self.sync(PYTHON_REPO)

    def test_ignored_house_files_are_reported_until_tracked(self):
        subprocess.run(["git", "init", "-q", str(self.target)], check=True)
        (self.target / ".gitignore").write_text(".claude/*\n")
        self.sync(PYTHON_REPO)
        paths = [".claude/skills/finish-pr/SKILL.md", ".house/lock.json"]
        self.assertEqual(sync.ignored_paths(self.target, paths), [".claude/skills/finish-pr/SKILL.md"])
        (self.target / ".gitignore").write_text(".claude/*\n!.claude/skills/\n")
        self.assertEqual(sync.ignored_paths(self.target, paths), [])

    def test_a_folder_outside_git_has_nothing_ignored(self):
        self.assertEqual(sync.ignored_paths(self.target, [".house/lock.json"]), [])

    def test_every_repo_in_the_example_renders(self):
        for name, settings in sync.load_repos(HUB / "repos.example.toml").items():
            with self.subTest(repo=name):
                ecosystems = ["github-actions"] + [ecosystem for ecosystem, _ in sync.DEPENDABOT_MANIFESTS]
                files = sync.managed_files(name, settings, has_node=True, ecosystems=ecosystems)
                self.assertIn(".house/verify.py", files)

    def test_the_ci_matrix_carries_each_repo_sync_pr_labels(self):
        result = subprocess.run(
            [sys.executable, str(HUB / "tools" / "sync.py"), "--repos", str(HUB / "repos.example.toml"), "--list-json"],
            capture_output=True,
            text=True,
            check=True,
        )
        labels = {repo["name"]: repo["labels"] for repo in json.loads(result.stdout)}
        self.assertEqual(labels["example-web"], "ci-mac")
        self.assertEqual(labels["example-site"], "")

    def test_sync_pr_labels_must_be_a_list(self):
        repos = Path(self.temp.name) / "repos.toml"
        repos.write_text('[repos.demo]\nlanguages = ["python"]\nsync_pr_labels = "ci-mac"\n')
        with self.assertRaises(SystemExit):
            sync.load_repos(repos)


class VerifyTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.target = Path(self.temp.name)
        (self.target / "CLAUDE.md").write_text("# Demo\n")
        writes, deletes = sync.plan_changes("demo", PYTHON_REPO, self.target, "abc1234")
        sync.apply_changes(self.target, writes, deletes)
        write_pyproject(self.target, '[tool.ruff]\nextend = ".house/ruff.toml"\n')

    def tearDown(self):
        self.temp.cleanup()

    def test_a_synced_repo_passes(self):
        result = run_verify(self.target)
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_an_edited_house_file_fails(self):
        page = self.target / ".house/style/general.md"
        page.write_text(page.read_text() + "\nA local tweak.\n")
        result = run_verify(self.target)
        self.assertEqual(result.returncode, 1)
        self.assertIn(".house/style/general.md: edited here", result.stdout)

    def test_a_removed_claude_block_fails(self):
        (self.target / "CLAUDE.md").write_text("# Demo\n")
        result = run_verify(self.target)
        self.assertEqual(result.returncode, 1)
        self.assertIn("CLAUDE.md", result.stdout)

    def test_a_removed_or_changed_edit_hook_fails_and_other_settings_do_not(self):
        path = self.target / ".claude/settings.json"
        claude_settings = json.loads(path.read_text())
        path.write_text(json.dumps(claude_settings | {"model": "opus"}))
        self.assertEqual(run_verify(self.target).returncode, 0)
        claude_settings["hooks"]["PostToolUse"][0]["matcher"] = "Edit"
        path.write_text(json.dumps(claude_settings))
        self.assertIn("edit hook is missing or was changed", run_verify(self.target).stdout)
        path.unlink()
        self.assertEqual(run_verify(self.target).returncode, 1)

    def test_a_repo_still_on_its_own_edit_hook_passes(self):
        own = {"hooks": {"PostToolUse": [{"matcher": "Edit", "hooks": [{"type": "command", "command": "format.js"}]}]}}
        (self.target / ".claude/settings.json").write_text(json.dumps(own))
        writes, deletes = sync.plan_changes("demo", PYTHON_REPO, self.target, "abc1234")
        sync.apply_changes(self.target, writes, deletes)
        self.assertEqual(run_verify(self.target).returncode, 0)

    def test_ruff_settings_owned_by_the_hub_fail(self):
        write_pyproject(
            self.target,
            '[tool.ruff]\nextend = ".house/ruff.toml"\nline-length = 120\n\n[tool.ruff.lint]\nselect = ["E"]\n'
            'extend-ignore = ["B905"]\n',
        )
        result = run_verify(self.target)
        self.assertEqual(result.returncode, 1)
        self.assertIn("ruff line-length", result.stdout)
        self.assertIn("ruff lint.select", result.stdout)
        self.assertIn("ruff lint.extend-ignore", result.stdout)

    def verify_ci(self, top_level, runs_on, name="ci.yml"):
        workflow = self.target / ".github" / "workflows" / name
        workflow.parent.mkdir(parents=True, exist_ok=True)
        workflow.write_text(f"name: CI\n\n{top_level}\njobs:\n  test:\n    runs-on: {runs_on}\n")
        return run_verify(self.target)

    def test_ci_with_read_permissions_and_a_movable_runner_passes(self):
        read_only = "permissions:\n  contents: read # never write\n"
        for runs_on in ("${{ vars.CI_RUNNER || 'ubuntu-latest' }}", "nas", ">-\n      ${{ vars.CI_RUNNER }}"):
            result = self.verify_ci(read_only, runs_on)
            self.assertEqual(result.returncode, 0, result.stdout)

    def test_ci_without_top_level_permissions_or_with_write_ones_fails(self):
        runner = "${{ vars.CI_RUNNER || 'ubuntu-latest' }}"
        self.assertIn("no permissions at the top level", self.verify_ci("", runner).stdout)
        in_the_job = self.verify_ci("", f"{runner}\n    permissions:\n      contents: read")
        self.assertIn("no permissions at the top level", in_the_job.stdout)
        for gap in ("", "\n", "# why\n"):
            can_write = f"permissions:\n  contents: read\n{gap}  issues: write\n"
            self.assertIn("permissions can write", self.verify_ci(can_write, runner).stdout, gap)

    def test_ci_that_names_githubs_runner_fails_under_either_file_name(self):
        read_only = "permissions:\n  contents: read\n"
        for name in ("ci.yml", "tests.yml"):
            for runs_on in (
                "ubuntu-latest",
                '"ubuntu-24.04"',
                "[ubuntu-latest]",
                "\n    - ubuntu-latest",
                ">-\n      ubuntu-latest",
            ):
                result = self.verify_ci(read_only, runs_on, name)
                self.assertEqual(result.returncode, 1, runs_on)
                self.assertIn(f"{name}: a job names GitHub's runner", result.stdout)

    def test_dot_ruff_toml_wins_as_it_does_for_ruff(self):
        (self.target / ".ruff.toml").write_text("line-length = 80\n")
        (self.target / "ruff.toml").write_text('extend = ".house/ruff.toml"\n')
        result = run_verify(self.target)
        self.assertIn(".ruff.toml: ruff must have extend", result.stdout)

    def test_unreadable_house_files_cannot_be_checked(self):
        cases = [
            (".house/lock.json", b'{"files": {}, "languages": []}'),
            (".house/lock.json", b'{"hub": "x", "files": []}'),
            (".house/lock.json", b"[]"),
            ("CLAUDE.md", b"\xff\xfe not utf-8"),
            ("pyproject.toml", b"[tool.ruff\n"),
        ]
        for path, contents in cases:
            with self.subTest(path=path, contents=contents):
                original = (self.target / path).read_bytes()
                (self.target / path).write_bytes(contents)
                self.assertEqual(run_verify(self.target).returncode, 2)
                (self.target / path).write_bytes(original)

    def test_excludes_are_the_repo_own_business(self):
        write_pyproject(self.target, '[tool.ruff]\nextend = ".house/ruff.toml"\nextend-exclude = ["art"]\n')
        self.assertEqual(run_verify(self.target).returncode, 0)

    def test_ruff_without_the_extend_fails(self):
        write_pyproject(self.target, "[tool.ruff]\n")
        result = run_verify(self.target)
        self.assertIn('extend = ".house/ruff.toml"', result.stdout)

    def test_a_missing_lock_cannot_be_checked(self):
        (self.target / ".house/lock.json").unlink()
        self.assertEqual(run_verify(self.target).returncode, 2)

    def test_a_full_pr_body_passes(self):
        result = run_verify(self.target, "--pr-body", env={"PR_BODY": GOOD_PR_BODY})
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_only_automated_prs_skip_the_body_check(self):
        cases = [
            (verify_marker(), "baz8080", 0),
            ("", "dependabot[bot]", 0),
            ("", "claude[bot]", 1),
            ("", "baz8080", 1),
        ]
        for body, author, expected in cases:
            with self.subTest(author=author, marked=bool(body)):
                env = {"PR_BODY": body, "PR_AUTHOR": author}
                self.assertEqual(run_verify(self.target, "--pr-body", env=env).returncode, expected)

    def test_a_pr_body_without_new_words_fails(self):
        body = GOOD_PR_BODY.replace("## New words", "")
        result = run_verify(self.target, "--pr-body", env={"PR_BODY": body})
        self.assertEqual(result.returncode, 1)
        self.assertIn("New words", result.stdout)

    def test_a_pr_body_without_where_to_look_or_simplify_fails(self):
        body = GOOD_PR_BODY.split("## Where to look")[0].replace("**Simplify:**", "")
        result = run_verify(self.target, "--pr-body", env={"PR_BODY": body})
        self.assertEqual(result.returncode, 1)
        self.assertIn("Where to look", result.stdout)
        self.assertIn("/simplify", result.stdout)

    def test_a_pr_body_without_the_cold_read_fails(self):
        body = GOOD_PR_BODY.replace("- **Cold read:** nothing stopped it.\n", "")
        result = run_verify(self.target, "--pr-body", env={"PR_BODY": body})
        self.assertEqual(result.returncode, 1)
        self.assertIn("fresh reader", result.stdout)

    def read_closely_result(self, group):
        """The check's result for GOOD_PR_BODY with this text as its Read closely group."""
        before, after = GOOD_PR_BODY.split("**Read closely** (about 10 of 40 changed lines)\n")
        body = f"{before}{group}\n\n**Skim**{after.split('**Skim**')[1]}"
        return run_verify(self.target, "--pr-body", env={"PR_BODY": body})

    def test_read_closely_lines_named_without_a_link_fail(self):
        for unlinked in ("`site.py:10-20`", "site.py:10", "`lib/late/site.py:10`", "build.gradle:4"):
            groups = [
                f"**Read closely**\n- {unlinked}: why.",
                f"**Read closely**\n* {unlinked}: why.",
                f"**Read closely:** {unlinked}",
            ]
            for group in groups:
                with self.subTest(group=group):
                    result = self.read_closely_result(group)
                    self.assertEqual(result.returncode, 1, result.stdout)
                    self.assertIn(f"names {unlinked.strip('`')} without a link", result.stdout)

    def test_a_read_closely_link_to_one_line_must_give_the_line_number(self):
        blob = "https://github.com/acme/demo/blob/0a1b2c3"
        by_accident = [
            f"[limits.py]({blob}/limits.py#L7)",
            f"[limits.py:7-20]({blob}/limits.py#L7)",
            f"[limits.py:70]({blob}/limits.py#L7)",
            f"{blob}/limits.py#L7.",
        ]
        for link in by_accident:
            with self.subTest(link=link):
                result = self.read_closely_result(f"**Read closely**\n- {link} the one number.")
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("links one line of limits.py (#L7)", result.stdout)
                self.assertIn("[limits.py:7]", result.stdout)

    def test_read_closely_links_with_brackets_a_title_or_a_bare_range_pass(self):
        blob = "https://github.com/acme/demo/blob/0a1b2c3"
        fine = [
            f"[`rows[0]` in site.py:10-20]({blob}/site.py#L10-L20)",
            f'[site.py:10-20]({blob}/site.py#L10-L20 "the threshold")',
            f"{blob}/site.py#L10-L20",
            "the admin at http://example.com:8080, mini.local:3000 and 127.0.0.1:8282",
            f"[site.py:10-20]({blob}/site.py#L10-L20) **Skim:** limits.py:7",
            f"[site.py:10-20]({blob}/site.py#L10-L20)\n\n### Skim\n- limits.py:7",
        ]
        for entry in fine:
            with self.subTest(entry=entry):
                result = self.read_closely_result(f"**Read closely**\n- {entry}: why.")
                self.assertEqual(result.returncode, 0, result.stdout)

    def test_a_where_to_look_link_in_backticks_fails(self):
        address = "https://github.com/acme/demo/blob/0a1b2c3/site.py#L10-L20"
        broken = [
            f"[site.py:10-20](`` {address}) ``",
            f"[site.py:10-20](````` {address} `````)",
            f"[site.py:10-20](`{address}`)",
        ]
        for link in broken:
            for group in ("Read closely", "Skim"):
                with self.subTest(link=link, group=group):
                    body = GOOD_PR_BODY.replace(f"**{group}**", f"**{group}**\n- {link}: why.\n")
                    result = run_verify(self.target, "--pr-body", env={"PR_BODY": body})
                    self.assertEqual(result.returncode, 1, result.stdout)
                    self.assertIn(f"its address is in backticks. {address} ", result.stdout)

    def test_a_link_in_backticks_outside_where_to_look_passes(self):
        broken_link = "[site.py](`https://github.com/acme/demo`)"
        body = f"{broken_link}\n\n{GOOD_PR_BODY}\n## Notes\n{broken_link}\n"
        result = run_verify(self.target, "--pr-body", env={"PR_BODY": body})
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_where_to_look_with_only_a_skip_line_passes(self):
        body = GOOD_PR_BODY.split("**Read closely**")[0] + "**Skip** site.py:10, a comment.\n"
        result = run_verify(self.target, "--pr-body", env={"PR_BODY": body})
        self.assertEqual(result.returncode, 0, result.stdout)


if __name__ == "__main__":
    unittest.main()
