"""Deduplicate repeat journal-creation requests."""
from alembic import op
import sqlalchemy as sa

revision = "f7863c29a501"
down_revision = "d4c2e680193b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("journal_entries", sa.Column("request_id", sa.String(36)))
    op.add_column("journal_entries", sa.Column("request_digest", sa.String(64)))
    op.create_index("uq_journal_entries_request_id", "journal_entries", ["request_id"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_journal_entries_request_id", table_name="journal_entries")
    op.drop_column("journal_entries", "request_digest")
    op.drop_column("journal_entries", "request_id")
