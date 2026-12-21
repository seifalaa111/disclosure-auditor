"""Ticker / name to CIK resolution against SEC's official company_tickers.json."""
from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass

from .client import SecClient

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"


@dataclass(frozen=True)
class CompanyMatch:
    cik: str
    ticker: str
    name: str
    match: str  # ticker_exact | ticker_prefix | name


def normalize_cik(value: str | int) -> str:
    digits = re.sub(r"\D", "", str(value))
    if not digits or len(digits) > 10:
        raise ValueError(f"Invalid CIK: {value!r}")
    return digits.zfill(10)


_WORD = re.compile(r"[a-z0-9]+")
_STOP = {"inc", "corp", "corporation", "co", "company", "ltd", "plc", "the", "holdings", "group", "llc", "lp", "sa", "nv", "ag"}


def _tokens(text: str) -> list[str]:
    return _WORD.findall(text.lower().replace("&", " and "))


class CompanyIndex:
    def __init__(self, client: SecClient) -> None:
        self.client = client
        self._rows: list[tuple[str, str, str]] = []  # (cik, ticker, name)
        self._loaded_at = 0.0
        self._lock = threading.Lock()
        self.source_from_cache = False

    def _ensure(self) -> None:
        with self._lock:
            if self._rows and time.time() - self._loaded_at < 24 * 3600:
                return
            resp = self.client.get(TICKERS_URL, kind="tickers")
            data = resp.json()
            rows = []
            for entry in data.values():
                rows.append((normalize_cik(entry["cik_str"]), str(entry["ticker"]).upper(), str(entry["title"])))
            self._rows = rows
            self._loaded_at = time.time()
            self.source_from_cache = resp.from_cache

    def search(self, query: str, limit: int = 10) -> list[CompanyMatch]:
        q = query.strip()
        if not q:
            return []
        self._ensure()
        results: list[CompanyMatch] = []
        seen: set[str] = set()

        def add(cik: str, ticker: str, name: str, kind: str) -> None:
            if cik in seen or len(results) >= limit:
                return
            seen.add(cik)
            results.append(CompanyMatch(cik, ticker, name, kind))

        if re.fullmatch(r"\d{1,10}", q):
            cik = normalize_cik(q)
            for c, t, n in self._rows:
                if c == cik:
                    add(c, t, n, "cik")
            return results

        uq = q.upper()
        for c, t, n in self._rows:
            if t == uq:
                add(c, t, n, "ticker_exact")
        for c, t, n in self._rows:
            if t.startswith(uq) and len(uq) >= 1:
                add(c, t, n, "ticker_prefix")
                if len(results) >= limit:
                    break
        qtok = [w for w in _tokens(q) if w not in _STOP] or _tokens(q)
        if qtok:
            scored: list[tuple[int, int, str, str, str]] = []
            for c, t, n in self._rows:
                ntok = _tokens(n)
                if all(any(w.startswith(qt) for w in ntok) for qt in qtok):
                    starts = 0 if ntok and ntok[0].startswith(qtok[0]) else 1
                    scored.append((starts, len(n), c, t, n))
            scored.sort()
            for _, _, c, t, n in scored:
                add(c, t, n, "name")
        return results

    def lookup(self, cik: str) -> CompanyMatch | None:
        self._ensure()
        cik = normalize_cik(cik)
        for c, t, n in self._rows:
            if c == cik:
                return CompanyMatch(c, t, n, "cik")
        return None
