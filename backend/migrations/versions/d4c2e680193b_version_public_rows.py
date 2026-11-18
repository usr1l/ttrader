"""Preserve source occurrences and normalized public observations."""
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision = "d4c2e680193b"
down_revision = "e75a1dc80b42"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "research_releases",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("import_id", sa.Integer, sa.ForeignKey("research_imports.id"), index=True, nullable=False),
        sa.Column("observed_at", sa.DateTime, nullable=False, index=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error", sa.String(512)),
        sa.Column("verified_days", sa.JSON, nullable=False),
    )
    op.create_table(
        "research_row_versions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("release_id", sa.Integer, sa.ForeignKey("research_releases.id"), index=True, nullable=False),
        sa.Column("measurement_date", sa.Date, nullable=False, index=True),
        sa.Column("cusip", sa.String(9), nullable=False),
        sa.Column("values", sa.JSON(none_as_null=True)),
        sa.UniqueConstraint("release_id", "measurement_date", "cusip", name="uq_research_row_version"),
    )
    # The pre-migration tables retained only one normalized value per key.
    # Pin that surviving state at migration time. Historical absences and
    # conflict precedence cannot be reconstructed from the projection alone.
    conn = op.get_bind()
    now = datetime.now(UTC).replace(tzinfo=None)
    conn.execute(sa.text("""
        INSERT INTO research_releases (import_id, observed_at, status, error, verified_days)
        SELECT id, :now, CASE WHEN status='error' THEN 'error' ELSE 'legacy' END, error, '[]'
        FROM research_imports ORDER BY retrieved_at, id
    """), {"now": now})
    fields = {
        "short_interest": ("settlement_date", "''", (
            "shares_short", "previous_shares_short", "average_daily_volume", "days_to_cover", "revision")),
        "short_sale_volume": ("trade_date", "''", (
            "short_volume", "short_exempt_volume", "total_volume", "markets")),
        "fail_balances": ("settlement_date", "cusip", ("quantity", "description", "reference_price")),
    }
    for table, (day, cusip, values) in fields.items():
        args = ", ".join(f"'{field}', {field}" for field in values)
        conn.execute(sa.text(f"""
            INSERT INTO research_row_versions (release_id, measurement_date, cusip, "values")
            SELECT r.id, {day}, {cusip}, json_object({args}) FROM {table} AS v
            JOIN research_releases AS r ON r.import_id = v.import_id
        """))


def downgrade() -> None:
    op.drop_table("research_row_versions")
    op.drop_table("research_releases")
