# Bringing a repo onto the house style

Do this once per repo, as one PR made by hand, in a Claude Code session opened on that repo alone.
After it merges, the rollout workflow keeps the repo in step and no repo needs touching by hand.

This PR is the agreed exception to "one kind of change per PR" (`general.md`): it holds several
kinds, so each kind is its own commit (sync, config, format only, lint fixes, docs), and the PR
says so. Reviewers read it commit by commit.

## Steps

1. Clone this repo beside the target, then write the house files:
   `python3 ../baz8080-house-style/tools/sync.py --repos ../house-style-rollout/repos.toml --repo <name> --target .`
2. **Ruff** (Python repos): in `pyproject.toml` (or `ruff.toml`) put `extend = ".house/ruff.toml"`
   under `[tool.ruff]` and delete `line-length`, `select` and `ignore`. Keep excludes, per-file
   ignores and pytest settings. Then, as **separate commits** listed in `.git-blame-ignore-revs`:
   - `uv run ruff format` (format only, nothing else in the commit);
   - `uv run ruff check --fix` for the auto-fixable rules, then fix the rest by hand. `B905`
     (`zip()` without `strict=`) changes behaviour when lengths differ: decide each one, don't
     add `strict=True` blind.
3. **Prettier** (JS repos with a `package.json`): the sync wrote `.prettierrc.json`. Run
   `npm run format`; if anything changes, that is its own formatting commit.

   **Spotless** (Java repos): add the plugin and google-java-format to the root build as
   `.house/style/java.md` shows, as its own commit. Then `./gradlew spotlessApply` as a
   format-only commit listed in `.git-blame-ignore-revs`, and show that `./gradlew build` still
   passes.
4. **CLAUDE.md**: the sync put the house-style block under the title. Delete the sections the
   house pages now hold (comments, punctuation, review and draft/ready rules), leaving only
   what is particular to this repo. Point at `.house/` where a section used to explain a shared
   rule.
5. **docs/code-style.md**: cut it down to this repo's additions only: its shared helpers and
   where they live, its spacing scale and colour variables, its owner's rules (with the page and
   rule number they change, as in "general 1"). A name the repo uses on purpose (a framework's
   short name) goes in the repo list's `style.allow`, so the shared style check allows it too. Open it
   with:
   "Adds to `.house/style/`. Everything there applies."
6. **Account skills**: once every repo carries `.claude/skills/review-effort`, `review-guide` and
   `finish-pr`, remove the uploaded `review-effort` and `review-guide` plugins from claude.ai so
   there is one copy of each.
7. **Edit hook**: the sync adds the house hook to `.claude/settings.json`. If the repo has its own
   edit hook, the sync adds nothing, because two formatters can't safely run on one file at once.
   Remove the repo's hook, then sync again. Leave hooks for other events alone. If `.gitignore`
   ignores `.claude/`, add an exception for `settings.json`.
8. Run `python3 .house/verify.py`, the repo's full checks, then `finish-pr`.

## After onboarding

The rollout skips a repo until it has `.house/lock.json`, then keeps it in step. It rebuilds the
`house-style/sync` branch from `main` on every run, so never commit to that branch. When a shared
config change (a new ruff rule) would fail a repo's CI, land the fix in that repo first.
