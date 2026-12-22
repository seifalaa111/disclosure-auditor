"""Schema objects the ORM cannot express: the keyword index over claims and the append-only review history.

SQLite uses an FTS5 table kept in sync by triggers; PostgreSQL uses a GIN index over the same text and a trigger function.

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


# PostgreSQL: the same two guarantees. The keyword index is a GIN expression index (hybrid._bm25 queries the same
# expression); review events may not be updated, and may be deleted only when their finding is already gone.
PG_FTS_EXPR = "to_tsvector('english', coalesce(subject, '') || ' ' || text)"
PG_DDL = [
    f"CREATE INDEX IF NOT EXISTS ix_claims_fts ON claims USING gin ({PG_FTS_EXPR})",
    """CREATE OR REPLACE FUNCTION review_events_append_only() RETURNS trigger AS $$
    BEGIN
        IF TG_OP = 'UPDATE' THEN
            RAISE EXCEPTION 'review_events is append-only' USING ERRCODE = 'restrict_violation';
        END IF;
        IF EXISTS (SELECT 1 FROM findings WHERE id = OLD.finding_id) THEN
            RAISE EXCEPTION 'review_events is append-only' USING ERRCODE = 'restrict_violation';
        END IF;
        RETURN OLD;
    END $$ LANGUAGE plpgsql""",
    "DROP TRIGGER IF EXISTS review_events_no_update ON review_events",
    "CREATE TRIGGER review_events_no_update BEFORE UPDATE ON review_events FOR EACH ROW EXECUTE FUNCTION review_events_append_only()",
    "DROP TRIGGER IF EXISTS review_events_no_delete ON review_events",
    "CREATE TRIGGER review_events_no_delete BEFORE DELETE ON review_events FOR EACH ROW EXECUTE FUNCTION review_events_append_only()",
]
PG_DROP = [
    "DROP TRIGGER IF EXISTS review_events_no_delete ON review_events",
    "DROP TRIGGER IF EXISTS review_events_no_update ON review_events",
    "DROP FUNCTION IF EXISTS review_events_append_only()",
    "DROP INDEX IF EXISTS ix_claims_fts",
]


def create_extras(conn: Connection) -> None:
    ddl = {"sqlite": SQLITE_DDL, "postgresql": PG_DDL}.get(conn.dialect.name)
    if ddl is None:
        raise RuntimeError(f"Unsupported database dialect {conn.dialect.name!r}: use SQLite or PostgreSQL")
    for stmt in ddl:
        conn.execute(text(stmt))


def drop_extras(conn: Connection) -> None:
    for stmt in {"sqlite": SQLITE_DROP, "postgresql": PG_DROP}.get(conn.dialect.name, []):
        conn.execute(text(stmt))
