"""PreToolUse hook (Bash): before a `git commit`, scan what is staged in this repository and block the commit when it
would publish a secret.

Blocks (exit code 2, reason on stderr) when:
- a `.env` file other than `.env.example` is staged, or
- an added line contains something shaped like a provider key or a private key.

A match counts as a placeholder, and does not block, only when it contains an obvious placeholder word (invalid, test,
fake, example, dummy, xyz, reallooking), so labelled fake keys in tests can still be committed. Any other command
passes through untouched. Standard library only; run with any Python 3.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

KEY_PATTERNS = [
    re.compile(r"sk-ant-[A-Za-z0-9_-]{8,}"),
    re.compile(r"sk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"AIza[0-9A-Za-z_-]{30,}"),
    re.compile(r"gsk_[A-Za-z0-9]{20,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
]
PLACEHOLDER = re.compile(r"invalid|test|fake|example|dummy|xyz|reallooking", re.IGNORECASE)


def git(root: str, *args: str) -> str:
    return subprocess.run(["git", "-C", root, *args], capture_output=True, text=True, encoding="utf-8", errors="replace").stdout


def problems(root: str) -> list[str]:
    found = []
    for name in git(root, "diff", "--cached", "--name-only", "--diff-filter=ACMR").splitlines():
        base = name.rsplit("/", 1)[-1]
        if base.startswith(".env") and base != ".env.example":
            found.append(f"{name}: environment file staged (keys live only in the git-ignored .env)")
    current = ""
    for line in git(root, "diff", "--cached", "-U0", "--no-color").splitlines():
        if line.startswith("+++ "):
            current = line[6:] if line.startswith("+++ b/") else line[4:]
            continue
        if not line.startswith("+"):
            continue
        for pattern in KEY_PATTERNS:
            for m in pattern.finditer(line):
                if not PLACEHOLDER.search(m.group(0)):
                    found.append(f"{current}: added line contains a key-shaped value ({m.group(0)[:6]}...)")
    return found


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    command = (payload.get("tool_input") or {}).get("command") or ""
    if payload.get("tool_name") != "Bash" or not re.search(r"\bgit\b[^\n|;&]*\bcommit\b", command):
        return 0
    root = os.environ.get("CLAUDE_PROJECT_DIR") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    found = problems(root)
    if found:
        print("Commit blocked by .claude/hooks/check_staged.py:\n" + "\n".join(f"- {p}" for p in found), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
