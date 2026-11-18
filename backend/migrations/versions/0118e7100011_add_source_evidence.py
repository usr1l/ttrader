"""Store normalized public source evidence and scoped ticker associations."""
from alembic import op
import sqlalchemy as sa

revision = "0118e7100011"
down_revision = "0118c011ec70"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("source_scope_links",
        sa.Column("ticker", sa.String(16), primary_key=True),
        sa.Column("scope", sa.String(180), primary_key=True),
        sa.Column("first_seen_at", sa.DateTime, nullable=False))
    op.create_table("source_evidence_versions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("dataset", sa.String(48), nullable=False),
        sa.Column("scope", sa.String(180), nullable=False),
        sa.Column("key", sa.String(512), nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("day", sa.Date, nullable=False),
        sa.Column("values", sa.JSON(none_as_null=True)),
        sa.Column("unit", sa.String(100), nullable=False),
        sa.Column("source_version", sa.String(150), nullable=False),
        sa.Column("source_url", sa.String(2048), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("payload_digest", sa.String(64), nullable=False),
        sa.Column("published_at", sa.DateTime),
        sa.Column("publication_day", sa.Date),
        sa.Column("timezone", sa.String(60)),
        sa.Column("available_at", sa.DateTime, nullable=False),
        sa.Column("first_seen_at", sa.DateTime, nullable=False),
        sa.Column("retrieved_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("dataset", "scope", "key", "revision", name="uq_source_evidence_revision"))
    op.create_index("ix_source_evidence_date", "source_evidence_versions", ["dataset", "scope", "day", "available_at"])


def downgrade():
    op.drop_table("source_evidence_versions")
    op.drop_table("source_scope_links")
