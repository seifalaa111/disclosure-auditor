"""Shared helpers for the evaluation scripts. Run every script with the backend virtual environment from the repository
root, for example `backend\\.venv\\Scripts\\python evaluation\\export_pairs.py`. They read the database the API uses
(DATABASE_URL or backend/data/auditor.db) and never write to it."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVAL = ROOT / "evaluation"
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")  # Settings resolves the data folder relative to the backend

from app.db import session_scope  # noqa: E402,F401


def commit_sha() -> str:
    try:
        sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "backend/app"], capture_output=True, text=True, cwd=ROOT).stdout.strip()
        return sha + ("+uncommitted engine changes" if dirty else "")
    except OSError:
        return "unknown"


def claim_key(acc: str, start: int, end: int) -> str:
    """A claim's identity that survives a fresh database: the filing and the character span."""
    return f"{acc}:{start}-{end}"


def item_id(*parts: str) -> str:
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:10]


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2, sort_keys=True)
        fh.write("\n")
