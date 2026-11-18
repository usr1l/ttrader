"""Durable research collection queue, artifact references, and per-recipient progress."""
from alembic import op
import sqlalchemy as sa

revision = "0118c011ec70"
down_revision = "f7863c29a501"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("collection_enrollments",
        sa.Column("ticker", sa.String(16), primary_key=True), sa.Column("last_planned", sa.Date),
        sa.Column("start_date", sa.Date), sa.Column("listing_source", sa.String(2048)),
        sa.Column("last_capture_slot", sa.DateTime))
    op.create_table("collection_providers",
        sa.Column("name", sa.String(40), primary_key=True), sa.Column("available_at", sa.DateTime),
        sa.Column("lease_token", sa.String(36)), sa.Column("lease_until", sa.DateTime))
    op.create_table("collection_resources",
        sa.Column("key", sa.String(64), primary_key=True), sa.Column("digest", sa.String(64)),
        sa.Column("source_url", sa.Text), sa.Column("media_type", sa.String(128)),
        sa.Column("retrieved_at", sa.DateTime), sa.Column("expires_at", sa.DateTime),
        sa.Column("lease_token", sa.String(36)), sa.Column("lease_until", sa.DateTime))
    op.create_table("collection_jobs",
        sa.Column("id", sa.Integer, primary_key=True), sa.Column("identity", sa.String(64), nullable=False, unique=True),
        sa.Column("resource_key", sa.String(64), sa.ForeignKey("collection_resources.key"), nullable=False),
        sa.Column("provider", sa.String(40), sa.ForeignKey("collection_providers.name"), nullable=False),
        sa.Column("dataset", sa.String(32), nullable=False), sa.Column("symbol", sa.String(16)),
        sa.Column("interval", sa.String(16), nullable=False), sa.Column("detail", sa.Text, nullable=False),
        sa.Column("start", sa.Date, nullable=False), sa.Column("end", sa.Date, nullable=False),
        sa.Column("priority", sa.Integer, nullable=False),
        sa.Column("lease_token", sa.String(36)), sa.Column("lease_until", sa.DateTime))
    op.create_index("ix_collection_work", "collection_jobs", ["priority", "lease_until", "end"])
    op.create_table("collection_targets",
        sa.Column("job_id", sa.Integer, sa.ForeignKey("collection_jobs.id"), primary_key=True),
        sa.Column("ticker", sa.String(16), primary_key=True), sa.Column("consumers", sa.Integer, nullable=False),
        sa.Column("status", sa.String(16), nullable=False), sa.Column("attempts", sa.Integer, nullable=False),
        sa.Column("next_at", sa.DateTime), sa.Column("message", sa.Text, nullable=False),
        sa.Column("first", sa.Date), sa.Column("last", sa.Date), sa.Column("count", sa.Integer, nullable=False),
        sa.Column("gaps", sa.JSON, nullable=False), sa.Column("completed_at", sa.DateTime),
        sa.Column("last_success", sa.DateTime))
    op.create_index("ix_collection_targets_due", "collection_targets", ["status", "next_at", "job_id"])
    op.create_index("ix_collection_targets_ticker", "collection_targets", ["ticker", "status"])


def downgrade() -> None:
    for name in ("collection_targets", "collection_jobs", "collection_resources",
                 "collection_providers", "collection_enrollments"):
        op.drop_table(name)
