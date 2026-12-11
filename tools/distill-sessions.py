#!/usr/bin/env python3
"""Distil Claude Code session transcripts (JSONL) into small, redacted evidence digests.

A long build session can be tens of megabytes: tool output, file dumps and thinking
signatures. The lessons live in a small part of it: what the owner asked for, where
they corrected the assistant, which commands failed, what was retried and what was
decided. This script keeps that part, redacts personal data at source, and splits
the result into parts a mining agent can read in one go.

Usage:
    python3 -I tools/distill-sessions.py OUT_DIR SESSION.jsonl [SESSION.jsonl ...]
    python3 -I tools/distill-sessions.py OUT_DIR ~/.claude/projects/<project-dir>/

A directory argument means every *.jsonl in it, plus subagent transcripts in
<session-id>/subagents/ when --subagents is given.

Output (OUT_DIR is meant to stay local and gitignored):
    <session-id>.partNN.md   chronological digest, about --part-chars each
    index.json               per-session stats: span, counts, parts

Markers in the digest, so agents can grep:
    [OWNER]       a message the owner typed
    [CORRECTION]  an owner message that reads like a correction or a standing rule
    [ANSWER]      the owner's answer to a question the assistant asked
    [DENIED]      the owner rejected a tool call
    [ERROR]       a tool call failed (with the call that caused it)
    [CLAUDE]      assistant text shown to the owner (trimmed)
    [TOOL]        a one-line summary of a tool call
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path

REDACTIONS = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S), "<PRIVATE_KEY>"),
    (re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), "<AWS_ACCESS_KEY>"),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"), "<GITHUB_TOKEN>"),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"), "<GITHUB_TOKEN>"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}\b"), "<API_KEY>"),
    (re.compile(r"\b(?:rzp|sk|pk|rk)_(?:live|test)_[A-Za-z0-9]{8,}\b"), "<PAYMENT_KEY>"),
    (re.compile(r"\bxox[abpr]-[A-Za-z0-9\-]{10,}\b"), "<SLACK_TOKEN>"),
    (re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b"), "<JWT>"),
    (re.compile(r"(?i)\b(bearer|token|secret|password|passwd|api[_-]?key)(\s*[:=]\s*|\s+)(['\"]?)[^\s'\"]{8,}"), r"\1\2\3<REDACTED>"),
    (re.compile(r"mongodb(?:\+srv)?://[^\s'\"]+"), "<MONGODB_URI>"),
    (re.compile(r"\b\d+\+[A-Za-z0-9\-]+@users\.noreply\.github\.com\b"), "<NOREPLY_EMAIL>"),
    (re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"), "<EMAIL>"),
    (re.compile(r"(?<![\d.])\d{12}(?![\d.])"), "<AWS_ACCOUNT_ID>"),
    (re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"), "<IP>"),
    (re.compile(r"(?<!\w)\+?\d[\d \-]{9,}\d(?!\w)"), "<PHONE>"),
]

CORRECTION = re.compile(
    r"(?i)\b(no[,.!]|not that|don'?t|do not|never|always|instead|wrong|stop|why (did|are|is)|"
    r"should(n'?t)? have|from now on|every time|make sure|remember|i said|again|revert|undo|"
    r"missing|forgot|not working|broken|still)\b"
)
NOISE = re.compile(r"<system-reminder>.*?</system-reminder>|<local-command-caveat>.*?</local-command-caveat>", re.S)
DENIED = re.compile(r"(?i)user (doesn't want to proceed|rejected|denied)|permission (to use|for) .* (was )?denied")


def redact(text: str) -> str:
    for pattern, repl in REDACTIONS:
        text = pattern.sub(repl, text)
    return text


def trim(text: str, n: int) -> str:
    text = text.strip()
    return text if len(text) <= n else text[:n] + f" …[+{len(text) - n} chars]"


def block_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def tool_summary(block: dict) -> str:
    name = block.get("name", "?")
    inp = block.get("input") or {}
    for key in ("description", "command", "file_path", "pattern", "query", "url", "prompt", "skill"):
        if key in inp and inp[key]:
            detail = str(inp[key]).replace("\n", " ⏎ ")
            extra = ""
            if key == "description" and "command" in inp:
                extra = " :: " + trim(str(inp["command"]).replace("\n", " ⏎ "), 220)
            return f"{name}: {trim(detail, 220)}{extra}"
    return f"{name}: {trim(json.dumps(inp)[:300], 220)}"


def distil(path: Path, assistant_chars: int):
    """Yield (timestamp, marker, text) for the parts of one transcript that carry signal."""
    pending = {}  # tool_use_id -> summary, so errors can show their cause
    asked = set()  # tool_use_ids of AskUserQuestion calls
    with path.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            kind = rec.get("type")
            if kind not in ("user", "assistant"):
                continue
            ts = (rec.get("timestamp") or "")[:16].replace("T", " ")
            msg = rec.get("message") or {}
            content = msg.get("content")
            origin = (rec.get("origin") or {}).get("kind")

            if kind == "user":
                if origin in ("task-notification", "peer"):
                    continue
                if isinstance(content, str) or any(
                    isinstance(b, dict) and b.get("type") == "text" for b in (content or [])
                ):
                    text = NOISE.sub("", block_text(content)).strip()
                    if text and not text.startswith("<command-") and not text.startswith("<local-command-stdout"):
                        marker = "CORRECTION" if CORRECTION.search(text) else "OWNER"
                        yield ts, marker, text
                for b in content if isinstance(content, list) else []:
                    if not isinstance(b, dict) or b.get("type") != "tool_result":
                        continue
                    tid = b.get("tool_use_id")
                    out = block_text(b.get("content"))
                    if tid in asked:
                        yield ts, "ANSWER", trim(out, 1500)
                    elif DENIED.search(out[:400]):
                        yield ts, "DENIED", f"{pending.get(tid, '?')}\n    -> {trim(out, 400)}"
                    elif b.get("is_error"):
                        yield ts, "ERROR", f"{pending.get(tid, '?')}\n    -> {trim(out, 600)}"
            else:
                for b in content if isinstance(content, list) else []:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "text" and b.get("text", "").strip():
                        yield ts, "CLAUDE", trim(b["text"], assistant_chars)
                    elif b.get("type") == "tool_use":
                        summary = tool_summary(b)
                        pending[b.get("id")] = summary
                        if b.get("name") == "AskUserQuestion":
                            asked.add(b.get("id"))
                            qs = (b.get("input") or {}).get("questions") or []
                            summary = "AskUserQuestion: " + " | ".join(q.get("question", "") for q in qs)
                        yield ts, "TOOL", summary


def collect(paths, subagents):
    for p in paths:
        p = Path(os.path.expanduser(p))
        if p.is_dir():
            for f in sorted(p.glob("*.jsonl")):
                yield f, f.stem
                if subagents:
                    for s in sorted((p / f.stem / "subagents").glob("*.jsonl")):
                        yield s, f"{f.stem}.sub-{s.stem}"
        elif p.suffix == ".jsonl":
            yield p, p.stem


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out_dir")
    ap.add_argument("inputs", nargs="+")
    ap.add_argument("--part-chars", type=int, default=120_000)
    ap.add_argument("--assistant-chars", type=int, default=700)
    ap.add_argument("--subagents", action="store_true", help="also distil subagent transcripts")
    args = ap.parse_args()

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    index = {}
    for path, sid in collect(args.inputs, args.subagents):
        counts, first, last = {}, None, None
        parts, buf = [], []
        size = 0

        def flush():
            nonlocal buf, size
            if buf:
                name = f"{sid}.part{len(parts) + 1:02d}.md"
                (out / name).write_text("".join(buf), encoding="utf-8")
                parts.append(name)
                buf, size = [], 0

        for ts, marker, text in distil(path, args.assistant_chars):
            first = first or ts
            last = ts or last
            counts[marker] = counts.get(marker, 0) + 1
            entry = f"\n[{marker}] {ts}\n{redact(text)}\n" if marker != "TOOL" else f"[TOOL] {redact(text)}\n"
            buf.append(entry)
            size += len(entry)
            if size >= args.part_chars:
                flush()
        flush()
        index[sid] = {"source_bytes": path.stat().st_size, "span": [first, last], "counts": counts, "parts": parts}
        print(f"{sid}: {path.stat().st_size / 1e6:.1f} MB -> {len(parts)} part(s) {counts}", file=sys.stderr)

    (out / "index.json").write_text(json.dumps(index, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
