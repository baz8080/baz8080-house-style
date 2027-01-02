# house-style

How I work across my repos, where Claude Code writes most of the code and I review it, often from
a phone. This repo holds the rules and the skills that make that work, and the same files are
copied into every repo I work on, so every session follows them, local or in the cloud.

## The loop

Every change goes on a branch and through a draft PR. When the work is done, before the PR is
marked ready, the `finish-pr` skill runs five steps in order:

1. **[`review-effort`](skills/review-effort/SKILL.md)** picks how hard to review from the size and
   risk of the diff: one low review for a small, well-understood change; medium then low for a
   normal one; high then medium for anything touching data, money, auth or a wide refactor. Never
   more than two rounds; after that it hands back to me with what's left.
2. **`/simplify`** runs in every review round, against the style pages below. Reviews look for
   bugs; this looks for code that is harder to read than it needs to be.
3. **The cold read** runs in every review round too. A fresh reader gets the functions the
   branch added or changed and the style pages, but not the PR's description or the conversation
   behind it. It lists each place it had to stop and work something out. Those get fixed, or the
   review summary says why not.
4. **The words check** runs in every review round too. A fresh reader gets the new and changed
   words and [writing.md](standards/style/writing.md), but not the code. It flags any line a
   person wouldn't say. The PR lists these words under **New words**, so I can read them first.
5. **[`review-guide`](skills/review-guide/SKILL.md)** ends the PR description with a **Where to
   look** section that sorts the diff by how much a person needs to see it:

   ```
   ## Where to look

   **Read closely** (about 40 of 310 changed lines)
   - store.py:120-148 `rebuild`: deletes and rewrites the archive; no test covers a failed read.
   - site.py:88 the 30-minute threshold for "stale" is a judgement call.

   **Skim**
   - parse.py: new branch for the feed's empty status, tested in test_parse.py.

   **Skip**
   - Docs, CLAUDE.md, formatting.
   ```

   I read the two to six places that need a person and let the tools vouch for the rest.

The PR description also carries a review summary: the level of each review and why, whether more
review is worth it, what `/simplify` found, and where the cold read stopped. A CI check refuses a
ready PR without it, so the loop is something the repo enforces, not a request in a prompt.

Other habits that go with it, in [pull-requests.md](standards/workflow/pull-requests.md): PRs stay
drafts (CI skips drafts) until the work and its reviews are done, so each PR costs one or two CI
runs, and nothing merges until I say "merge". [records.md](standards/workflow/records.md) puts
follow-ups in issues, with the same labels in every repo, and decisions in dated notes. Once a week
Claude goes through the issues and fixes what it can.
[sessions.md](standards/workflow/sessions.md) says what a session may do on its own and what needs
my yes.

## How the code should read

Agents write code that works but often reads badly: one-letter names, comments that tell the story
of the change instead of the reason, helpers written again because the existing one wasn't found.
These pages are the rules, written so an agent can follow them and a review can check them.

| Page | Covers |
|---|---|
| [general.md](standards/style/general.md) | Every language: names, fields, shared helpers, function size, comments, dead code, changing code safely |
| [practice.md](standards/style/practice.md) | Every language: what tests must hold, how outside data fails safely, where stored data lives and how it is written, secrets, shell scripts, dates and times |
| [writing.md](standards/style/writing.md) | Prose in code, docs, commits and replies: punctuation, commit messages, tone, putting a decision to me |
| [python.md](standards/style/python.md) | ruff, uv, and what Python adds |
| [kotlin.md](standards/style/kotlin.md) | ktlint, and what Kotlin adds |
| [java.md](standards/style/java.md) | google-java-format through Spotless, Gradle, and what Java adds |
| [javascript.md](standards/style/javascript.md) | Prettier, JS, TypeScript and Node |
| [html-css.md](standards/style/html-css.md) | Templates, escaping, accessibility, shared CSS looks, the cascade trap |
| [models.md](standards/style/models.md) | Repos that call a model: who pays for which job, keys, spend, prompt versions, timeouts, tests |
| [sites.md](standards/style/sites.md) | Repos with a public site: visitor privacy, page weight, reader words, indexing |

Each repo adds its own page (`docs/code-style.md`) for its shared helpers and any rule it changes,
naming the rule and the reason. Formatters own layout, and a check on the lines a branch changes
refuses new short names, em dashes, and comments that say who, when or which issue. Old code is
fixed when a change touches it, not in one big rewrite.

## How it stays the same everywhere

My repos had drifted: eight copies of the same seven rules, worded eight ways, with two line
lengths, three versions of the review rule and eight style-check scripts. Now there is one copy,
here.

- `tools/sync.py` writes these files into a repo: the pages under `.house/`, the skills under
  `.claude/skills/`, the shared ruff and Prettier settings, a small CI workflow, and one line in
  the repo's `CLAUDE.md`, `@.house/CLAUDE.md`, which imports the pages for that repo's languages.
  Because it is all in the repo, local and cloud sessions see the same rules.
- `.house/verify.py` runs in each repo's CI and fails if a house file was edited there, if
  `CLAUDE.md` lost its import, or if the repo set its own line length or lint rules. A rule changes
  here or not at all.
- `.house/style_check.py` runs in each repo's CI too: one check of the lines a PR changes, in
  Python, JavaScript, TypeScript, Kotlin, HTML and CSS, instead of a script in each repo.
- `.house/after_edit.py` runs each time Claude edits a file. It formats the file and runs the style
  check on it. The sync adds it to `.claude/settings.json` and leaves the repo's other settings alone.
- A scheduled workflow in a private repo (it holds the list of repos, some of them private) runs
  the sync and opens a PR in any repo that is behind. `repos.example.toml` shows the list's shape.
- `tools/merge_sync_prs.py` merges those PRs in one go. It leaves any whose checks haven't passed. I
  start it with a button in the same private repo.

To bring a repo on for the first time, see [docs/onboarding.md](docs/onboarding.md).

## Using any of this

The skills are plain Markdown: copy a `SKILL.md` into your own `.claude/skills/<name>/` and change
my name to yours. They mention Barry because they were written for me.

```bash
python3 -m unittest discover -s tests -t .   # the sync and verify tests
```
