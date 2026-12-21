"""AI provider usage details and review idempotency keys.

review_events gets a plain ADD COLUMN (no table rebuild), so its append-only triggers stay in place.

Revision ID: a1c4e9d20b11
Revises: 6bb8cfe82761
Create Date: 2026-12-21
"""
from alembic import op
import sqlalchemy as sa

revision = "a1c4e9d20b11"
down_revision = "6bb8cfe82761"
branch_labels = None
depends_on = None


def upgrade() -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("review_events")}
    if "request_id" not in cols:  # may survive a downgrade (see downgrade)
        op.add_column("review_events", sa.Column("request_id", sa.String(length=64), nullable=True))
    op.create_index("ux_review_events_request_id", "review_events", ["request_id"], unique=True)
    op.add_column("model_usage", sa.Column("error_kind", sa.String(length=30), nullable=True))
    with op.batch_alter_table("model_usage") as batch:
        batch.alter_column("cost_usd_estimate", existing_type=sa.Float(), nullable=True)


def downgrade() -> None:
    with op.batch_alter_table("model_usage") as batch:
        batch.alter_column("cost_usd_estimate", existing_type=sa.Float(), nullable=False)
        batch.drop_column("error_kind")
    op.drop_index("ux_review_events_request_id", table_name="review_events")
    # SQLite cannot drop a column without rebuilding the table, which would drop the append-only triggers; the
    # request_id column is left in place on downgrade.
