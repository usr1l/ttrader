"""Preserve unreported option counts and identify ambiguous historical zeros."""
from alembic import op
import sqlalchemy as sa

revision = "c617a84d23e9"
down_revision = "b72e4d0396a1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("options_history", "unusual_options"):
        with op.batch_alter_table(table) as batch:
            for field in ("volume", "open_interest"):
                batch.alter_column(field, existing_type=sa.Integer(), nullable=True)
            batch.add_column(sa.Column("legacy_counts", sa.Boolean(), nullable=False,
                                       server_default=sa.false()))
        op.execute(sa.text(f"UPDATE {table} SET legacy_counts = true "
                           "WHERE volume = 0 OR open_interest = 0"))


def downgrade() -> None:
    # The old schema cannot distinguish missing, confirmed zero and ambiguous zero.
    for table in ("options_history", "unusual_options"):
        if op.get_bind().execute(sa.text(
            f"SELECT 1 FROM {table} WHERE volume IS NULL OR open_interest IS NULL "
            "OR (NOT legacy_counts AND (volume = 0 OR open_interest = 0)) LIMIT 1"
        )).first():
            raise ValueError(f"{table} contains count provenance that the old schema cannot preserve")
    for table in ("options_history", "unusual_options"):
        with op.batch_alter_table(table) as batch:
            batch.drop_column("legacy_counts")
            for field in ("volume", "open_interest"):
                batch.alter_column(field, existing_type=sa.Integer(), nullable=False)
