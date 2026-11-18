"""Clear historic measurements derived from undated Polygon snapshots."""
import re

from alembic import op
import sqlalchemy as sa

revision = "0119a0010001"
down_revision = "0118e9150de4"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""UPDATE options_ohlcv
        SET open_interest=NULL, iv=NULL, delta=NULL, gamma=NULL, theta=NULL, vega=NULL
        WHERE json_type(raw_json, '$.snapshot') = 'object'
          AND json_type(raw_json, '$.bar') = 'object'""")
    conn = op.get_bind()
    # Previous HTTP errors could include the credential in a request URL.
    for column in ("error_message", "metrics_json", "missing_data_json"):
        rows = conn.execute(sa.text(f"SELECT id, {column} FROM training_runs WHERE {column} LIKE '%apiKey=%'")).all()
        for run_id, value in rows:
            cleaned = re.sub(r"""([?&]apiKey=)[^&\s"'<>\\]+""", r"\1[redacted]", value, flags=re.I)
            if cleaned != value:
                conn.execute(sa.text(f"UPDATE training_runs SET {column}=:value WHERE id=:id"),
                             {"value": cleaned, "id": run_id})


def downgrade():
    # The original provider payload remains available for inspection.
    pass
