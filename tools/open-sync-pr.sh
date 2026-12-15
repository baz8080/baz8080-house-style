#!/usr/bin/env bash
# Run inside a target repo's checkout after tools/sync.py has written to it. Commits any change to
# the house-style/sync branch and opens or updates that repo's sync PR.
#   open-sync-pr.sh <owner/repo> <hub commit> <hub checkout>
set -euo pipefail
target_repo="$1"
hub_commit="$2"
hub_dir="$3"
branch="house-style/sync"

if [ -z "$(git status --porcelain)" ]; then
  echo "$target_repo is up to date"
  exit 0
fi

git config user.name "house-style sync"
git config user.email "house-style-sync@users.noreply.github.com"
git switch -C "$branch"
git add -A
git commit -q -m "House style: sync to ${hub_commit:0:7}"
git push -f origin "$branch"

changes=$(git -C "$hub_dir" log --format='- %s' -n 20 -- standards skills templates tools/verify.py)
body=$(cat <<BODY
<!-- house-style: automated PR, files reviewed elsewhere -->
Copies the house style from baz8080/baz8080-house-style at ${hub_commit:0:7}. Every file here
was reviewed in that repo, so this PR needs no review rounds of its own: merge it when CI passes.

Recent house-style changes:
$changes

## Where to look
**Skip**
- \`.house/\`, \`.claude/skills/\`, \`.github/workflows/house.yml\`, \`.prettierrc.json\` and the
  CLAUDE.md block: copied unchanged from baz8080/baz8080-house-style.
BODY
)

existing=$(gh pr list --repo "$target_repo" --head "$branch" --state open --json number --jq '.[0].number // empty')
if [ -n "$existing" ]; then
  gh pr edit "$existing" --repo "$target_repo" --title "House style: sync to ${hub_commit:0:7}" --body "$body"
else
  gh pr create --repo "$target_repo" --head "$branch" --title "House style: sync to ${hub_commit:0:7}" --body "$body"
fi
