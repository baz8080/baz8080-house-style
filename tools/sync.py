"""Copy the house style into one repo's checkout.

    python3 tools/sync.py --repos repos.toml --repo my-repo --target ../my-repo          # write
    python3 tools/sync.py --repos repos.toml --repo my-repo --target ../my-repo --check  # exit 1 if stale
    python3 tools/sync.py --repos repos.toml --list-json                                # CI matrix

repos.toml lists the repos and their languages (see repos.example.toml). It is kept apart from
this repo so the list can stay private.

Writes .house/ (style pages, workflow, configs, verify.py, lock.json), the shared skills under
.claude/skills/, the house CI workflow, .github/dependabot.yml, a shared .prettierrc.json for JavaScript repos with a
package.json, and the managed import block in CLAUDE.md. Files a language no longer needs are
removed. lock.json only changes when a managed file does, so a hub commit that changes nothing here
opens no PR. A write exits 1 if the repo's .gitignore would keep a managed file out of a commit.
"""

import argparse
import hashlib
import json
import subprocess
import sys
import tomllib
from pathlib import Path

HUB = Path(__file__).resolve().parents[1]
OWNER = "baz8080"
HUB_REPO = f"{OWNER}/baz8080-house-style"
LANGUAGES = ("python", "kotlin", "java", "javascript", "html-css")
# Pages only some repos need, chosen in repos.toml: models.md for repos that call a model, sites.md for
# repos with a public site.
PAGES = ("models", "sites")
SKILLS = ("review-effort", "review-guide", "finish-pr")
LOCK = ".house/lock.json"
SHARED_STYLE_CHECK = ".house/style_check.py"
HOUSE_WORKFLOW = ".github/workflows/house.yml"
BLOCK_BEGIN = f"<!-- house-style:begin - managed by {HUB_REPO}; change it there, not here -->"
BLOCK_END = "<!-- house-style:end -->"
CLAUDE_BLOCK = f"{BLOCK_BEGIN}\n@.house/CLAUDE.md\n{BLOCK_END}\n"
# The package ecosystems Dependabot watches at a repo's root, each with the files that show the repo
# uses it. GitHub Actions is always watched.
DEPENDABOT_MANIFESTS = (
    ("uv", ("uv.lock",)),
    ("npm", ("package.json",)),
    ("gradle", ("settings.gradle.kts", "settings.gradle", "build.gradle.kts", "build.gradle")),
)
# Ecosystem and directory are unquoted, as hand-written configs have them, so a repo's own test that
# reads the file finds the same text.
DEPENDABOT_UPDATE = """\
  - package-ecosystem: {ecosystem}
    directory: {directory}
    schedule:
      interval: "monthly"
    cooldown:
      default-days: 7
    groups:
      {group}-routine:
        applies-to: version-updates
        patterns: ["*"]
      {group}-security:
        applies-to: security-updates
        patterns: ["*"]
"""


def load_repos(repos_path):
    with open(repos_path, "rb") as file:
        repos = tomllib.load(file)["repos"]
    for name, settings in repos.items():
        unknown = set(settings["languages"]) - set(LANGUAGES)
        if unknown:
            raise SystemExit(f"repos.toml: {name} has unknown languages {sorted(unknown)}")
        style = settings.get("style", {})
        if not style_is_valid(style):
            raise SystemExit(
                f"repos.toml: {name} style takes allow, a list of one-letter names, and exclude, a list of paths"
            )
        unknown = set(settings.get("pages", [])) - set(PAGES)
        if unknown:
            raise SystemExit(f"repos.toml: {name} has unknown pages {sorted(unknown)}")
        labels = settings.get("sync_pr_labels", [])
        if not isinstance(labels, list) or not all(isinstance(label, str) and "," not in label for label in labels):
            raise SystemExit(f"repos.toml: {name} sync_pr_labels must be a list of labels without commas")
    return repos


def style_is_valid(style):
    if not isinstance(style, dict) or set(style) - {"allow", "exclude"}:
        return False
    allow, exclude = style.get("allow", []), style.get("exclude", [])
    # A string would pass the item checks as a list of its characters, and exclude half the repo.
    if not isinstance(allow, list) or not isinstance(exclude, list):
        return False
    one_letter = all(isinstance(short, str) and len(short) == 1 for short in allow)
    return one_letter and all(isinstance(prefix, str) and prefix for prefix in exclude)


def read_hub(relative_path):
    return (HUB / relative_path).read_text()


def style_check_line(settings):
    shared = f"`python3 {SHARED_STYLE_CHECK}`"
    if "style_check" in settings:
        return (
            f"Its changed-lines style check is `{settings['style_check']}`, and CI also runs the shared one, {shared}."
        )
    return f"Its changed-lines style check is {shared}, which CI also runs on every PR."


def house_claude_md(name, settings):
    languages = settings["languages"]
    imports = ["@style/general.md", "@style/practice.md", "@style/writing.md"]
    imports += [f"@style/{language}.md" for language in LANGUAGES if language in languages]
    imports += [f"@style/{page}.md" for page in PAGES if page in settings.get("pages", [])]
    imports += ["@workflow/pull-requests.md", "@workflow/records.md", "@workflow/sessions.md"]
    template = read_hub("templates/house-CLAUDE.md")
    return template.format(
        repo=name,
        hub=HUB_REPO,
        imports="\n".join(imports),
        languages=", ".join(languages),
        style_check=style_check_line(settings),
    )


def prettier_config(settings):
    config = json.loads(read_hub("standards/config/prettierrc.json"))
    config.update(settings.get("prettier", {}))
    return json.dumps(config, indent=2) + "\n"


def directory_path(directory):
    """A Dependabot directory as written in the config: "/" for the root, no trailing slash."""
    return (directory or "/").rstrip("/") or "/"


def dependabot_config(settings, ecosystems):
    """.github/dependabot.yml: every ecosystem at the root, then the repo's extra directories and ignores."""
    extra = settings.get("dependabot", {})
    ignores = extra.get("ignore", [])
    updates = [(ecosystem, "/") for ecosystem in ecosystems]
    updates += [(entry["ecosystem"], directory_path(entry["directory"])) for entry in extra.get("directories", [])]
    if len(set(updates)) < len(updates):
        raise SystemExit(f"repos.toml: dependabot lists an ecosystem and directory twice: {updates}")
    unmatched = [
        entry for entry in ignores if (entry["ecosystem"], directory_path(entry.get("directory"))) not in updates
    ]
    if unmatched:
        raise SystemExit(f"repos.toml: dependabot ignore matches no watched ecosystem and directory: {unmatched}")
    parts = [read_hub("templates/dependabot.yml")]
    for ecosystem, directory in updates:
        group = ecosystem + directory.rstrip("/").replace("/", "-")
        parts.append(DEPENDABOT_UPDATE.format(ecosystem=ecosystem, directory=directory, group=group))
        if (ecosystem, directory) == ("github-actions", "/"):
            # verify.py refuses any change to house.yml in the repo; the hub moves its actions instead.
            parts.append(f"    exclude-paths:\n      - {json.dumps(HOUSE_WORKFLOW)}\n")
        ignored = [
            entry
            for entry in ignores
            if (entry["ecosystem"], directory_path(entry.get("directory"))) == (ecosystem, directory)
        ]
        if ignored:
            parts.append("    ignore:\n")
        for entry in ignored:
            parts.append(f"      - dependency-name: {json.dumps(entry['dependency-name'])}\n")
            if "update-types" in entry:
                parts.append(f"        update-types: {json.dumps(entry['update-types'])}\n")
    return "".join(parts)


def managed_files(name, settings, *, has_node, ecosystems):
    """Every file the hub owns in this repo, as {path in the repo: contents}."""
    languages = settings["languages"]
    files = {
        ".house/CLAUDE.md": house_claude_md(name, settings),
        ".house/README.md": read_hub("templates/house-README.md").format(hub=HUB_REPO),
        ".house/verify.py": read_hub("tools/verify.py"),
        SHARED_STYLE_CHECK: read_hub("tools/style_check.py"),
        ".house/style/general.md": read_hub("standards/style/general.md"),
        ".house/style/practice.md": read_hub("standards/style/practice.md"),
        ".house/style/writing.md": read_hub("standards/style/writing.md"),
        ".house/workflow/pull-requests.md": read_hub("standards/workflow/pull-requests.md"),
        ".house/workflow/records.md": read_hub("standards/workflow/records.md"),
        ".house/workflow/sessions.md": read_hub("standards/workflow/sessions.md"),
        HOUSE_WORKFLOW: read_hub("templates/house.yml"),
        ".github/dependabot.yml": dependabot_config(settings, ecosystems),
    }
    for language in languages:
        files[f".house/style/{language}.md"] = read_hub(f"standards/style/{language}.md")
    for page in settings.get("pages", []):
        files[f".house/style/{page}.md"] = read_hub(f"standards/style/{page}.md")
    if "sites" in settings.get("pages", []):
        files[".house/never-link.txt"] = read_hub("standards/config/never-link.txt")
    if "python" in languages:
        files[".house/ruff.toml"] = read_hub("standards/config/ruff.toml")
    if "javascript" in languages and has_node:
        files[".prettierrc.json"] = prettier_config(settings)
    for skill in SKILLS:
        files[f".claude/skills/{skill}/SKILL.md"] = read_hub(f"skills/{skill}/SKILL.md")
    return files


def sha256(text):
    return hashlib.sha256(text.encode()).hexdigest()


def with_claude_block(claude_md):
    """CLAUDE.md with the managed block in place: replaced if present, else after the title."""
    if BLOCK_END in claude_md and "<!-- house-style:begin" in claude_md:
        before = claude_md[: claude_md.index("<!-- house-style:begin")]
        after = claude_md[claude_md.index(BLOCK_END) + len(BLOCK_END) :].lstrip("\n")
        return before + CLAUDE_BLOCK + ("\n" + after if after else "")
    lines = claude_md.splitlines(keepends=True)
    if lines and lines[0].startswith("# "):
        rest = "".join(lines[1:]).lstrip("\n")
        return lines[0] + "\n" + CLAUDE_BLOCK + ("\n" + rest if rest else "")
    return CLAUDE_BLOCK + ("\n" + claude_md if claude_md else "")


def hub_commit():
    result = subprocess.run(["git", "-C", str(HUB), "rev-parse", "HEAD"], capture_output=True, text=True)
    return result.stdout.strip() or "uncommitted"


def has_package_json(target):
    """Whether the repo has a package.json at its root or one folder down.

    .prettierrc.json goes only to a JavaScript repo that has one: without Node, nothing runs
    Prettier, and the file would only suggest it does.
    """
    return (target / "package.json").exists() or any(target.glob("*/package.json"))


def package_ecosystems(target):
    return ["github-actions"] + [
        ecosystem
        for ecosystem, manifests in DEPENDABOT_MANIFESTS
        if any((target / manifest).exists() for manifest in manifests)
    ]


def style_settings(settings):
    """The shared style check's settings for this repo, as lock.json records them for it to read."""
    style = settings.get("style", {})
    return {"allow": sorted(style.get("allow", [])), "exclude": sorted(style.get("exclude", []))}


def plan_changes(name, settings, target, commit):
    """What sync would write and delete in the target, as (writes, deletes)."""
    files = managed_files(name, settings, has_node=has_package_json(target), ecosystems=package_ecosystems(target))
    lock_path = target / LOCK
    old_lock = json.loads(lock_path.read_text()) if lock_path.exists() else {"files": {}}

    writes = {}
    for path, contents in files.items():
        current = target / path
        if not current.exists() or current.read_text() != contents:
            writes[path] = contents
    deletes = [path for path in old_lock["files"] if path not in files and (target / path).exists()]

    claude_path = target / "CLAUDE.md"
    # A repo with no CLAUDE.md gets one with a title, so the house block isn't its first line.
    claude_md = claude_path.read_text() if claude_path.exists() else f"# {name}\n"
    if with_claude_block(claude_md) != claude_md:
        writes["CLAUDE.md"] = with_claude_block(claude_md)

    new_hashes = {path: sha256(contents) for path, contents in sorted(files.items())}
    style = style_settings(settings)
    settings_changed = (old_lock.get("languages"), old_lock.get("style")) != (settings["languages"], style)
    if writes or deletes or new_hashes != old_lock["files"] or settings_changed:
        lock = {
            "hub": HUB_REPO,
            "commit": commit,
            "repo": name,
            "languages": settings["languages"],
            "style": style,
            "files": new_hashes,
        }
        writes[LOCK] = json.dumps(lock, indent=2) + "\n"
    return writes, deletes


def apply_changes(target, writes, deletes):
    for path, contents in writes.items():
        destination = target / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(contents)
    for path in deletes:
        (target / path).unlink()


def ignored_paths(target, paths):
    """The paths git would leave out of a commit: ignored and not already tracked."""
    result = subprocess.run(
        ["git", "-C", str(target), "check-ignore", "--stdin"],
        input="\n".join(paths),
        capture_output=True,
        text=True,
    )
    # check-ignore exits 0 when some path is ignored, 1 when none is, and 128 outside a git repo.
    return result.stdout.split() if result.returncode == 0 else []


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repos", type=Path, required=True, help="the repos.toml to read")
    parser.add_argument("--repo", help="name in repos.toml")
    parser.add_argument("--target", type=Path, help="path to the repo's checkout")
    parser.add_argument("--commit", help="hub commit to record (default: this checkout's HEAD)")
    parser.add_argument("--check", action="store_true", help="change nothing; exit 1 if out of date")
    parser.add_argument("--list-json", action="store_true", help="print the repos for a CI matrix")
    args = parser.parse_args()

    repos = load_repos(args.repos)
    if args.list_json:
        matrix = [
            {
                "name": name,
                "github": f"{OWNER}/{settings.get('github', name)}",
                "labels": ",".join(settings.get("sync_pr_labels", [])),
            }
            for name, settings in repos.items()
        ]
        print(json.dumps(matrix))
        return 0
    if not args.repo or not args.target:
        parser.error("--repo and --target are needed")
    if args.repo not in repos:
        parser.error(f"{args.repo} is not in repos.toml")

    writes, deletes = plan_changes(args.repo, repos[args.repo], args.target, args.commit or hub_commit())
    for path in sorted(writes):
        print(f"write  {path}")
    for path in sorted(deletes):
        print(f"delete {path}")
    if args.check:
        return 1 if writes or deletes else 0
    apply_changes(args.target, writes, deletes)
    if not writes and not deletes:
        print(f"{args.repo} is up to date")
    managed = [*json.loads((args.target / LOCK).read_text())["files"], LOCK]
    ignored = ignored_paths(args.target, managed)
    if ignored:
        print("git ignores these house files, so a commit would leave them out:", file=sys.stderr)
        for path in ignored:
            print(f"  {path}", file=sys.stderr)
        print("Un-ignore them in the repo's .gitignore (for example !.claude/skills/).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
