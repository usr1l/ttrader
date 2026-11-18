"""Public short-interest, short-volume and SEC fail balances.

Revision ID: b72e4d0396a1
Revises: 9d5c182f7b21
"""
from alembic import op
import sqlalchemy as sa

revision = "b72e4d0396a1"
down_revision = "9d5c182f7b21"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "research_imports",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("ticker", sa.String(16), nullable=False, index=True),
        sa.Column("dataset", sa.String(32), nullable=False, index=True),
        sa.Column("source_url", sa.String(512), nullable=False),
        sa.Column("checksum", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("first_seen_at", sa.DateTime, nullable=False),
        sa.Column("retrieved_at", sa.DateTime, nullable=False),
        sa.Column("published_at", sa.DateTime),
        sa.Column("coverage_start", sa.Date),
        sa.Column("coverage_end", sa.Date),
        sa.Column("row_count", sa.Integer, nullable=False),
        sa.Column("error", sa.String(512)),
        sa.Column("archive_path", sa.String(512)),
        sa.UniqueConstraint("ticker", "dataset", "source_url", "checksum", name="uq_research_import_version"),
    )
    op.create_table(
        "short_interest",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("ticker", sa.String(16), nullable=False, index=True),
        sa.Column("settlement_date", sa.Date, nullable=False, index=True),
        sa.Column("shares_short", sa.Numeric(24, 6), nullable=False),
        sa.Column("previous_shares_short", sa.Numeric(24, 6)),
        sa.Column("average_daily_volume", sa.Numeric(24, 6)),
        sa.Column("days_to_cover", sa.Float),
        sa.Column("revision", sa.Boolean, nullable=False),
        sa.Column("import_id", sa.Integer, sa.ForeignKey("research_imports.id"), nullable=False),
        sa.UniqueConstraint("ticker", "settlement_date", name="uq_short_interest_date"),
    )
    op.create_table(
        "short_sale_volume",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("ticker", sa.String(16), nullable=False, index=True),
        sa.Column("trade_date", sa.Date, nullable=False, index=True),
        sa.Column("short_volume", sa.Numeric(24, 6), nullable=False),
        sa.Column("short_exempt_volume", sa.Numeric(24, 6), nullable=False),
        sa.Column("total_volume", sa.Numeric(24, 6), nullable=False),
        sa.Column("markets", sa.String(64), nullable=False),
        sa.Column("import_id", sa.Integer, sa.ForeignKey("research_imports.id"), nullable=False),
        sa.UniqueConstraint("ticker", "trade_date", name="uq_short_sale_volume_date"),
    )
    op.create_table(
        "fail_balances",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("ticker", sa.String(16), nullable=False, index=True),
        sa.Column("cusip", sa.String(9), nullable=False, index=True),
        sa.Column("settlement_date", sa.Date, nullable=False, index=True),
        sa.Column("quantity", sa.Integer, nullable=False),
        sa.Column("description", sa.String(255), nullable=False),
        sa.Column("reference_price", sa.Float),
        sa.Column("import_id", sa.Integer, sa.ForeignKey("research_imports.id"), nullable=False),
        sa.UniqueConstraint("ticker", "cusip", "settlement_date", name="uq_fail_balance_security_date"),
    )


def downgrade() -> None:
    for name in ("fail_balances", "short_sale_volume", "short_interest", "research_imports"):
        op.drop_table(name)
