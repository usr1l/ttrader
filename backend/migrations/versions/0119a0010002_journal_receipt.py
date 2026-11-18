"""Track the latest confirming receipt separately for each bar."""
from alembic import op
import sqlalchemy as sa

revision = "0119a0010002"
down_revision = "0119a0010001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("journal_bar_versions", sa.Column("last_confirmed_at", sa.DateTime(), nullable=True))


def downgrade():
    op.drop_column("journal_bar_versions", "last_confirmed_at")
