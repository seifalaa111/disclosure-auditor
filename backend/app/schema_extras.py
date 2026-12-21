"""Schema objects the ORM cannot express: FTS5 index over claims and append-only triggers.

Used by the Alembic migration and by tests that create the schema directly.
"""
from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.engine import Connection

SQLITE_DDL = [
    # Full-text index over claims (external content table, kept in sync by triggers).
    """CREATE VIRTUAL TABLE IF NOT EXISTS claims_fts USING fts5(
        text, subject, content='claims', content_rowid='id', tokenize='porter unicode61')""",
    """CREATE TRIGGER IF NOT EXISTS claims_ai AFTER INSERT ON claims BEGIN
        INSERT INTO claims_fts(rowid, text, subject) VALUES (new.id, new.text, new.subject); END""",
    """CREATE TRIGGER IF NOT EXISTS claims_ad AFTER DELETE ON claims BEGIN
        INSERT INTO claims_fts(claims_fts, rowid, text, subject) VALUES ('delete', old.id, old.text, old.subject); END""",
    """CREATE TRIGGER IF NOT EXISTS claims_au AFTER UPDATE ON claims BEGIN
        INSERT INTO claims_fts(claims_fts, rowid, text, subject) VALUES ('delete', old.id, old.text, old.subject);
        INSERT INTO claims_fts(rowid, text, subject) VALUES (new.id, new.text, new.subject); END""",
    # Review history is append-only.
    """CREATE TRIGGER IF NOT EXISTS review_events_no_update BEFORE UPDATE ON review_events BEGIN
        SELECT RAISE(ABORT, 'review_events is append-only'); END""",
    """CREATE TRIGGER IF NOT EXISTS review_events_no_delete BEFORE DELETE ON review_events
        WHEN (SELECT COUNT(*) FROM findings WHERE id = old.finding_id) > 0 BEGIN
        SELECT RAISE(ABORT, 'review_events is append-only'); END""",
]

SQLITE_DROP = [
    "DROP TRIGGER IF EXISTS review_events_no_delete",
    "DROP TRIGGER IF EXISTS review_events_no_update",
    "DROP TRIGGER IF EXISTS claims_au",
    "DROP TRIGGER IF EXISTS claims_ad",
    "DROP TRIGGER IF EXISTS claims_ai",
    "DROP TABLE IF EXISTS claims_fts",
]


def create_extras(conn: Connection) -> None:
    if conn.dialect.name != "sqlite":
        return
    for stmt in SQLITE_DDL:
        conn.execute(text(stmt))


def drop_extras(conn: Connection) -> None:
    if conn.dialect.name != "sqlite":
        return
    for stmt in SQLITE_DROP:
        conn.execute(text(stmt))
