"""Persist immutable journal evidence and note revisions."""
from alembic import op
import sqlalchemy as sa

revision = "e75a1dc80b42"
down_revision = "c617a84d23e9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("journal_listings",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("ticker", sa.String(16), nullable=False),
        sa.Column("stream_key", sa.String(128), nullable=False, unique=True),
        sa.Column("security_key", sa.String(128)),
        sa.Column("exchange", sa.String(64)),
        sa.Column("share_class", sa.String(128)),
        sa.Column("tracked", sa.Boolean, nullable=False),
        sa.Column("series_retrieved", sa.JSON, nullable=False),
        sa.Column("enrolled_at", sa.DateTime),
    )
    op.create_table("journal_listing_aliases",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("ticker", sa.String(16), nullable=False, index=True),
        sa.Column("listing_id", sa.Integer, sa.ForeignKey("journal_listings.id"), nullable=False),
        sa.Column("start", sa.Date, nullable=False),
        sa.Column("end", sa.Date, nullable=False),
        sa.Column("recorded_at", sa.DateTime, nullable=False),
        sa.Column("source_url", sa.String(2048), nullable=False),
    )
    op.create_table("journal_bar_versions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("listing_id", sa.Integer, sa.ForeignKey("journal_listings.id"), nullable=False),
        sa.Column("interval", sa.String(4), nullable=False),
        sa.Column("session_mode", sa.String(8), nullable=False),
        sa.Column("timestamp", sa.String(32), nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("first_seen_at", sa.DateTime, nullable=False),
        sa.Column("retrieved_at", sa.DateTime, nullable=False),
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("basis", sa.String(180), nullable=False),
        sa.Column("observation", sa.JSON, nullable=False),
        sa.Column("factors", sa.JSON, nullable=False),
        sa.Column("factor_method", sa.String(120), nullable=False),
        sa.Column("previous_digest", sa.String(64), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False, index=True),
        sa.UniqueConstraint("listing_id", "interval", "session_mode", "timestamp", "revision",
                            name="uq_journal_bar_revision"),
    )
    op.create_index("ix_journal_bar_available", "journal_bar_versions",
                    ["listing_id", "interval", "session_mode", "first_seen_at"])
    op.create_table("journal_entries",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("listing_id", sa.Integer, sa.ForeignKey("journal_listings.id"), nullable=False, index=True),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_table("journal_note_revisions",
        sa.Column("entry_id", sa.Integer, sa.ForeignKey("journal_entries.id"), primary_key=True),
        sa.Column("revision", sa.Integer, primary_key=True),
        sa.Column("bar_version_id", sa.Integer, sa.ForeignKey("journal_bar_versions.id")),
        sa.Column("edited_at", sa.DateTime, nullable=False),
        sa.Column("details", sa.JSON, nullable=False),
        sa.Column("attachments", sa.JSON, nullable=False),
    )
    op.create_table("journal_blobs",
        sa.Column("sha256", sa.String(64), primary_key=True),
        sa.Column("content", sa.LargeBinary, nullable=False),
    )


def downgrade() -> None:
    for name in ("journal_note_revisions", "journal_entries", "journal_blobs",
                 "journal_bar_versions", "journal_listing_aliases", "journal_listings"):
        op.drop_table(name)
