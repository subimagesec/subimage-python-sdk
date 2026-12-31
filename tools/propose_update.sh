#!/usr/bin/env bash
# Push the regenerated SDK to one rolling branch, and open its pull request.
# .github/workflows/update.yml calls this, and sets every variable that it uses.
set -euo pipefail

title="Update the SDK to the current API"
remote="https://x-access-token:${GH_TOKEN}@github.com/${GITHUB_REPOSITORY}.git"

number=$(gh pr list --head "$BRANCH" --base main --state open --json number --jq '.[0].number // empty')

git add -A
if git diff --cached --quiet; then
  if [[ -n "$number" ]]; then
    echo "::error::The SDK on main matches the API, so pull request $number is out of date. Close it."
    exit 1
  fi
  echo "The SDK on main matches the API."
  exit 0
fi

lease=""
if git fetch --quiet "$remote" "refs/heads/$BRANCH" 2>/dev/null; then
  lease=$(git rev-parse FETCH_HEAD)
  authors=$(git log --format=%ae "origin/main..$lease" | sort -u)
  if [[ -n "$authors" && "$authors" != "$BOT_EMAIL" ]]; then
    echo "::error::$BRANCH has commits from a person. Merge or close its pull request, delete the branch, then run this job again."
    exit 1
  fi
fi

git -c user.name="$BOT_NAME" -c user.email="$BOT_EMAIL" commit --quiet -m "$title"
if [[ -n "$lease" ]] && git diff --quiet "$lease" HEAD; then
  echo "$BRANCH already has this update."
else
  git push --quiet --force-with-lease="refs/heads/$BRANCH:$lease" "$remote" "HEAD:refs/heads/$BRANCH"
fi

if [[ -n "$number" ]]; then
  if [[ "$HAS_APP" != true ]]; then
    echo "::warning::Pull request $number is current, but a push without the app doesn't start CI. To run CI, close the pull request and reopen it."
  fi
  exit 0
fi
if [[ "$HAS_APP" != true ]]; then
  url="$GITHUB_SERVER_URL/$GITHUB_REPOSITORY/compare/main...$BRANCH?expand=1"
  echo "The SDK is behind the API. [Open the pull request]($url)." >> "$GITHUB_STEP_SUMMARY"
  echo "::error::The SDK is behind the API. Open the pull request: $url"
  exit 1
fi

gh pr create --head "$BRANCH" --base main --title "$title" --body "## Summary

- Copy the current public API specification, and generate the client from it.

## Test plan

- [ ] CI passes. If it says that an operation has no name, add the name to \`tools/names.txt\`.
- [ ] The diff of \`src/subimage/resources\` renames or removes no method, or the release notes say what to call instead."
