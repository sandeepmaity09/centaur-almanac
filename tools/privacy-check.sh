#!/usr/bin/env bash
# Fails if tracked files contain personal data that must never be published.
# Secrets are covered by gitleaks; this covers what gitleaks does not look for.
# Usage: tools/privacy-check.sh            (all tracked files)
#        tools/privacy-check.sh FILE...    (just these files)
set -euo pipefail

files=("$@")
if [ ${#files[@]} -eq 0 ]; then
  while IFS= read -r f; do files+=("$f"); done < <(git ls-files)
fi

# Lines that may legitimately match (licence text, this script, the redaction rules).
allow='LICENSE|LICENSE-CODE|tools/privacy-check\.sh|tools/distill-sessions\.py|PRIVACY\.md'

patterns=(
  '[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}'   # emails (noreply and example.com are allowed below)
  '(^|[^0-9.])[0-9]{12}([^0-9.]|$)'                  # 12-digit AWS account IDs
  'arn:aws:[a-z0-9-]+:[a-z0-9-]*:[0-9]{12}:'         # ARNs with an account ID
  'mongodb(\+srv)?://'                               # connection strings
  '/Users/[A-Za-z0-9._-]+/'                          # local home paths
)

fail=0
for f in "${files[@]}"; do
  [ -f "$f" ] || continue
  [[ "$f" =~ ^($allow)$ ]] && continue
  for p in "${patterns[@]}"; do
    hits=$(grep -nE "$p" "$f" | grep -vE 'users\.noreply\.github\.com|@example\.(com|org)|noreply@anthropic\.com' || true)
    if [ -n "$hits" ]; then
      echo "::error file=$f::possible personal data (pattern: $p)"
      echo "$hits" | sed 's/^/    /'
      fail=1
    fi
  done
done

if [ $fail -ne 0 ]; then
  echo "Privacy check failed. Redact the lines above (see PRIVACY.md) or, if a match is safe, explain it in the PR."
  exit 1
fi
echo "Privacy check passed (${#files[@]} files)."
