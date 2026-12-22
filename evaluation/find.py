"""Search a filing's text for the annotator: every sentence containing all the given words (case-insensitive).

Usage: python evaluation/find.py <filing_id> word [word ...]
Prints the character offset and the sentence; tables are included because they are part of the canonical text.
"""
from __future__ import annotations

import re
import sys

from common import session_scope
from sqlalchemy import select

from app.models import FilingDocument


def main(filing_id: int, words: list[str]) -> None:
    with session_scope() as s:
        doc = s.scalar(select(FilingDocument).where(FilingDocument.filing_id == filing_id))
        text = doc.canonical_text
    ws = [w.lower() for w in words]
    n = 0
    for m in re.finditer(r"[^.!?\n]+(?:[.!?](?=\S)[^.!?\n]*)*[.!?]?", text):
        sent = m.group(0).strip()
        low = sent.lower()
        if all(w in low for w in ws):
            n += 1
            print(f"[{m.start()}] {sent[:400]}")
            if n >= 25:
                print("... more")
                break
    if n == 0:
        print("no sentence contains all of", ws)


if __name__ == "__main__":
    main(int(sys.argv[1]), sys.argv[2:])
