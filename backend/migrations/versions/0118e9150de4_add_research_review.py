"""Persist rule versions, review decisions and reproducible investigation pins."""

from alembic import op
import sqlalchemy as sa

revision = "0118e9150de4"
down_revision = "0118e7100011"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "review_rule_versions",
        sa.Column("version", sa.Integer, primary_key=True),
        sa.Column("parameters", sa.JSON, nullable=False),
    )
    op.create_table(
        "review_candidates",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("listing_id", sa.Integer, sa.ForeignKey("journal_listings.id"), nullable=False),
        sa.Column("ticker", sa.String(16), index=True, nullable=False),
        sa.Column("event_date", sa.Date, index=True, nullable=False),
        sa.Column("origin", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("annotation", sa.String, nullable=False),
        sa.Column("entry_id", sa.Integer, sa.ForeignKey("journal_entries.id")),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("listing_id", "ticker", "event_date", "origin", name="uq_review_episode"),
    )
    op.create_table(
        "review_decisions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "candidate_id", sa.Integer, sa.ForeignKey("review_candidates.id"), index=True, nullable=False
        ),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("annotation", sa.String, nullable=False),
        sa.Column("decided_at", sa.DateTime, index=True, nullable=False),
    )
    op.create_table(
        "review_triggers",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "candidate_id", sa.Integer, sa.ForeignKey("review_candidates.id"), index=True, nullable=False
        ),
        sa.Column("bar_version_id", sa.Integer, sa.ForeignKey("journal_bar_versions.id"), nullable=False),
        sa.Column("rule_version", sa.Integer, sa.ForeignKey("review_rule_versions.version"), nullable=False),
        sa.Column("rule", sa.String(40), nullable=False),
        sa.Column("value", sa.Float, nullable=False),
        sa.Column("input_version_ids", sa.JSON, nullable=False),
        sa.UniqueConstraint("bar_version_id", "rule_version", "rule", name="uq_review_trigger_input"),
    )
    op.create_table(
        "research_investigations",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("definition", sa.JSON, nullable=False),
    )
    op.create_table(
        "research_comparison_pins",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "investigation_id",
            sa.Integer,
            sa.ForeignKey("research_investigations.id"),
            index=True,
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("summary", sa.JSON, nullable=False),
        sa.Column("snapshot", sa.JSON, nullable=False),
    )


def downgrade():
    for name in (
        "research_comparison_pins",
        "research_investigations",
        "review_triggers",
        "review_decisions",
        "review_candidates",
        "review_rule_versions",
    ):
        op.drop_table(name)
