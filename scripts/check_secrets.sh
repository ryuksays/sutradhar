#!/usr/bin/env bash
# Run before every push. Fails if anything that looks like a key is in tracked or staged files.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
patterns='AIza|BEGIN (RSA |EC )?PRIVATE KEY|"private_key"|ghp_[A-Za-z0-9]{20,}|github_pat_|xox[baprs]-'
if git grep -nIE "$patterns" -- . ':!scripts/check_secrets.sh'; then
  echo "SECRET SCAN: FAILED. Remove the lines above before pushing." >&2
  exit 1
fi
if git diff --cached -U0 -- . ':!scripts/check_secrets.sh' | grep -nE "$patterns"; then
  echo "SECRET SCAN: FAILED in staged changes." >&2
  exit 1
fi
echo "SECRET SCAN: clean"
