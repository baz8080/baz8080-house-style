#!/usr/bin/env bash
# Run inside a target repo's checkout after tools/sync.py has written to it. Commits any change to
# the house-style/sync branch and opens or updates that repo's sync PR.
#   open-sync-pr.sh <owner/repo> <hub commit> <hub checkout> [<labels, comma-separated>]
# Labels are on the PR before any CI run starts: a repo's CI can pick its runner by label, and adding
# a label later starts no run.
set -euo pipefail
target_repo="$1"
hub_commit="$2"
hub_dir="$3"
labels="${4:-}"
branch="house-style/sync"

if [ -z "$(git status --porcelain)" ]; then
  echo "$target_repo is up to date"
  exit 0
fi

existing=$(gh pr list --repo "$target_repo" --head "$branch" --state open --json number --jq '.[0].number // empty')
existing_draft=$(gh pr list --repo "$target_repo" --head "$branch" --state open --json isDraft --jq '.[0].isDraft // empty')
if [ -n "$existing" ] && [ -n "$labels" ]; then
  gh pr edit "$existing" --repo "$target_repo" --add-label "$labels"
fi

git config user.name "house-style sync"
git config user.email "house-style-sync@users.noreply.github.com"
git switch -C "$branch"
git add -A
git commit -q -m "House style: sync to ${hub_commit:0:7}"
git push -f origin "$branch"

changes=$(git -C "$hub_dir" log --format='- %s' -n 20 -- standards skills templates tools/verify.py tools/style_check.py tools/after_edit.py)
body=$(cat <<BODY
<!-- house-style: automated PR, files reviewed elsewhere -->
Copies the house style from baz8080/baz8080-house-style at ${hub_commit:0:7}. Every file here was reviewed in that repo, so this PR needs no review rounds of its own: merge it when CI passes.

Recent house-style changes:
$changes

## Where to look
**Skip**
- \`.house/\`, \`.claude/skills/\`, \`.github/workflows/house.yml\`, \`.prettierrc.json\`, the CLAUDE.md block and the edit hook in \`.claude/settings.json\`: copied unchanged from baz8080/baz8080-house-style.
BODY
)

title="House style: sync to ${hub_commit:0:7}"
if [ -n "$existing" ]; then
  gh pr edit "$existing" --repo "$target_repo" --title "$title" --body "$body"
  # A draft left by a run that stopped between opening and marking ready.
  if [ -n "$labels" ] && [ "$existing_draft" = "true" ]; then
    gh pr ready "$existing" --repo "$target_repo"
  fi
elif [ -n "$labels" ]; then
  # Opened as a draft, labelled, then marked ready, so the run that counts sees the labels.
  url=$(gh pr create --repo "$target_repo" --head "$branch" --title "$title" --body "$body" --draft)
  gh pr edit "$url" --add-label "$labels"
  gh pr ready "$url"
else
  gh pr create --repo "$target_repo" --head "$branch" --title "$title" --body "$body"
fi
