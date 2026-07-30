#!/usr/bin/env bash
# Push the current SLIDES.html to GitHub Pages.
# The deck is one self-contained file, so publishing is a copy and a commit.
set -euo pipefail

REPO="rajeshreddy-T/invisible-backdoor"
URL="https://rajeshreddy-t.github.io/invisible-backdoor/"
WORK="${TMPDIR:-/tmp}/slides-publish"
HERE="$(cd "$(dirname "$0")/.." && pwd)"

# file in the repo  ->  path published
FILES=( "SLIDES.html:index.html" "HUMAN-SCRIPT.html:script/index.html" )

for pair in "${FILES[@]}"; do
  src="${pair%%:*}"
  [ -f "$HERE/$src" ] || { echo "$src not found"; exit 1; }
  # Refuse to publish anything that reaches out to the network - these have to
  # render with no connection.
  if grep -qE '(src|href)="https?://' "$HERE/$src"; then
    echo "refusing: $src has external references"; exit 1
  fi
done

if [ ! -d "$WORK/.git" ]; then
  rm -rf "$WORK"
  git clone -q "https://github.com/$REPO.git" "$WORK"
fi

cd "$WORK"
git pull -q --rebase origin main
for pair in "${FILES[@]}"; do
  src="${pair%%:*}"; dst="${pair##*:}"
  mkdir -p "$(dirname "$dst")"
  cp "$HERE/$src" "$dst"
done

if git diff --quiet && [ -z "$(git status --porcelain)" ]; then
  echo "no changes — already published"
else
  SLIDES=$(grep -c '<section' index.html)
  git add -A
  git commit -q -m "Update slides and script ($SLIDES slides, $(date +%Y-%m-%d))"
  git push -q origin main
  echo "pushed $SLIDES slides + the spoken script"
fi

echo "waiting for the Pages build…"
for _ in $(seq 1 20); do
  sleep 10
  [ "$(gh api "repos/$REPO/pages" --jq .status 2>/dev/null)" = "built" ] && break
done
echo "slides : $URL"
echo "script : ${URL}script/"
