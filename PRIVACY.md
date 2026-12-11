# Privacy rules

This repo is public and is built from private material: session transcripts, private repos and cloud accounts. These rules decide what can come out.

## Never committed

- Raw transcripts (`*.jsonl`) and distilled digests (`digests/`, `raw/`). They are gitignored.
- Secrets of any kind: keys, tokens, passwords, connection strings, private keys.
- Personal data: emails (except GitHub noreply addresses), phone numbers, home paths, IP addresses.
- Cloud identifiers: account IDs, ARNs with account IDs, private resource URLs.
- Names of clients, employers or other third parties from private work.

## How findings are made safe

1. **At source.** `tools/distill-sessions.py` redacts while it distils, replacing values with markers such as `<EMAIL>` and `<AWS_ACCOUNT_ID>`.
2. **In the finding.** Mining agents write only short quotes (25 words or fewer), refer to the owner as "the owner", and describe third parties generically.
3. **Before merge.** Every pull request runs the **Privacy gate** workflow: gitleaks over the full history, and `tools/privacy-check.sh` for personal data. Run the second one locally with `bash tools/privacy-check.sh`.
4. **Owner review.** Nothing from a harvest is merged until the owner has read it.

GitHub secret scanning and push protection are on for this repo as a last line of defence.

## Commit identity

Commits use the GitHub noreply address, set per repo with `git config user.email "<id>+<login>@users.noreply.github.com"`, so a personal email never appears in public history.

## If something slips through

Rotate the secret first, then rewrite history (`git filter-repo`) and force-push, then check forks. Deleting the file in a new commit is not enough: the old commit is still public.
