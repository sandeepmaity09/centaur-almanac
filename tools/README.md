# Tools

## distill-sessions.py

Turns Claude Code session transcripts into small, redacted evidence digests that a mining agent can read whole.

```bash
# every session of one project (transcripts live in ~/.claude/projects/<encoded-path>/)
python3 -I tools/distill-sessions.py digests/ ~/.claude/projects/<encoded-path>/

# include subagent transcripts too
python3 -I tools/distill-sessions.py digests/ ~/.claude/projects/<encoded-path>/ --subagents
```

- Keeps: owner messages, likely corrections, answers to questions, denied tool calls, tool errors with their cause, assistant text (trimmed) and one line per tool call.
- Drops: tool output, file contents, thinking, notifications.
- Redacts at source: private keys, cloud and API keys, tokens, JWTs, connection strings, emails, 12-digit account IDs, IPs and phone-like numbers. It errs on the side of over-redacting.
- Output stays local: `digests/` and `*.jsonl` are gitignored. Only distilled findings are ever committed.

Harvest 01 shrank six sessions from about 95 MB to 1.4 MB (16 parts), roughly 68x.

Redaction is pattern-based, so treat it as a first pass, not a guarantee: anything published from the digests still goes through the privacy gate.
