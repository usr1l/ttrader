"""add training and options forecast tables

Revision ID: 9d5c182f7b21
Revises: f1f5b64e9592
Create Date: 2026-04-30 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "9d5c182f7b21"
down_revision: Union[str, Sequence[str], None] = "f1f5b64e9592"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "training_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("ticker", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("years", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("missing_data_json", sa.JSON(), nullable=False),
        sa.Column("metrics_json", sa.JSON(), nullable=False),
        sa.Column("selected_model_id", sa.Integer(), nullable=True),
        sa.Column("error_message", sa.String(length=512), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("training_runs", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_training_runs_created_at"), ["created_at"], unique=False)
        batch_op.create_index(batch_op.f("ix_training_runs_id"), ["id"], unique=False)
        batch_op.create_index(batch_op.f("ix_training_runs_status"), ["status"], unique=False)
        batch_op.create_index(batch_op.f("ix_training_runs_ticker"), ["ticker"], unique=False)

    op.create_table(
        "trained_models",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("ticker", sa.String(length=16), nullable=False),
        sa.Column("run_id", sa.Integer(), nullable=True),
        sa.Column("model_key", sa.String(length=128), nullable=False),
        sa.Column("model_kind", sa.String(length=64), nullable=False),
        sa.Column("artifact_path", sa.String(length=512), nullable=False),
        sa.Column("feature_columns_json", sa.JSON(), nullable=False),
        sa.Column("metrics_json", sa.JSON(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("selected", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["training_runs.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("ticker", "model_key", name="uq_trained_models_ticker_key"),
    )
    with op.batch_alter_table("trained_models", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_trained_models_created_at"), ["created_at"], unique=False)
        batch_op.create_index(batch_op.f("ix_trained_models_id"), ["id"], unique=False)
        batch_op.create_index(batch_op.f("ix_trained_models_model_key"), ["model_key"], unique=False)
        batch_op.create_index(batch_op.f("ix_trained_models_run_id"), ["run_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_trained_models_selected"), ["selected"], unique=False)
        batch_op.create_index(batch_op.f("ix_trained_models_ticker"), ["ticker"], unique=False)

    op.create_table(
        "options_ohlcv",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("ticker", sa.String(length=16), nullable=False),
        sa.Column("contract_symbol", sa.String(length=32), nullable=False),
        sa.Column("timestamp", sa.DateTime(), nullable=False),
        sa.Column("timeframe", sa.String(length=16), nullable=False),
        sa.Column("open", sa.Float(), nullable=False),
        sa.Column("high", sa.Float(), nullable=False),
        sa.Column("low", sa.Float(), nullable=False),
        sa.Column("close", sa.Float(), nullable=False),
        sa.Column("volume", sa.Integer(), nullable=False),
        sa.Column("vwap", sa.Float(), nullable=True),
        sa.Column("transactions", sa.Integer(), nullable=True),
        sa.Column("open_interest", sa.Integer(), nullable=True),
        sa.Column("iv", sa.Float(), nullable=True),
        sa.Column("delta", sa.Float(), nullable=True),
        sa.Column("gamma", sa.Float(), nullable=True),
        sa.Column("theta", sa.Float(), nullable=True),
        sa.Column("vega", sa.Float(), nullable=True),
        sa.Column("raw_json", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "contract_symbol",
            "timestamp",
            "timeframe",
            name="uq_options_ohlcv_contract_timeframe",
        ),
    )
    with op.batch_alter_table("options_ohlcv", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_options_ohlcv_contract_symbol"), ["contract_symbol"], unique=False)
        batch_op.create_index(batch_op.f("ix_options_ohlcv_id"), ["id"], unique=False)
        batch_op.create_index(batch_op.f("ix_options_ohlcv_ticker"), ["ticker"], unique=False)
        batch_op.create_index(batch_op.f("ix_options_ohlcv_timeframe"), ["timeframe"], unique=False)
        batch_op.create_index(batch_op.f("ix_options_ohlcv_timestamp"), ["timestamp"], unique=False)

    op.create_table(
        "option_contract_reference",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("ticker", sa.String(length=16), nullable=False),
        sa.Column("contract_symbol", sa.String(length=32), nullable=False),
        sa.Column("expiration", sa.String(length=16), nullable=False),
        sa.Column("strike", sa.Float(), nullable=False),
        sa.Column("side", sa.String(length=8), nullable=False),
        sa.Column("exercise_style", sa.String(length=32), nullable=False),
        sa.Column("shares_per_contract", sa.Integer(), nullable=False),
        sa.Column("primary_exchange", sa.String(length=32), nullable=False),
        sa.Column("currency", sa.String(length=8), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("raw_json", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("contract_symbol", name="uq_option_contract_reference_symbol"),
    )
    with op.batch_alter_table("option_contract_reference", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_option_contract_reference_active"), ["active"], unique=False)
        batch_op.create_index(batch_op.f("ix_option_contract_reference_contract_symbol"), ["contract_symbol"], unique=False)
        batch_op.create_index(batch_op.f("ix_option_contract_reference_expiration"), ["expiration"], unique=False)
        batch_op.create_index(batch_op.f("ix_option_contract_reference_id"), ["id"], unique=False)
        batch_op.create_index(batch_op.f("ix_option_contract_reference_side"), ["side"], unique=False)
        batch_op.create_index(batch_op.f("ix_option_contract_reference_ticker"), ["ticker"], unique=False)
        batch_op.create_index(batch_op.f("ix_option_contract_reference_updated_at"), ["updated_at"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("option_contract_reference", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_option_contract_reference_updated_at"))
        batch_op.drop_index(batch_op.f("ix_option_contract_reference_ticker"))
        batch_op.drop_index(batch_op.f("ix_option_contract_reference_side"))
        batch_op.drop_index(batch_op.f("ix_option_contract_reference_id"))
        batch_op.drop_index(batch_op.f("ix_option_contract_reference_expiration"))
        batch_op.drop_index(batch_op.f("ix_option_contract_reference_contract_symbol"))
        batch_op.drop_index(batch_op.f("ix_option_contract_reference_active"))
    op.drop_table("option_contract_reference")

    with op.batch_alter_table("options_ohlcv", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_options_ohlcv_timestamp"))
        batch_op.drop_index(batch_op.f("ix_options_ohlcv_timeframe"))
        batch_op.drop_index(batch_op.f("ix_options_ohlcv_ticker"))
        batch_op.drop_index(batch_op.f("ix_options_ohlcv_id"))
        batch_op.drop_index(batch_op.f("ix_options_ohlcv_contract_symbol"))
    op.drop_table("options_ohlcv")

    with op.batch_alter_table("trained_models", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_trained_models_ticker"))
        batch_op.drop_index(batch_op.f("ix_trained_models_selected"))
        batch_op.drop_index(batch_op.f("ix_trained_models_run_id"))
        batch_op.drop_index(batch_op.f("ix_trained_models_model_key"))
        batch_op.drop_index(batch_op.f("ix_trained_models_id"))
        batch_op.drop_index(batch_op.f("ix_trained_models_created_at"))
    op.drop_table("trained_models")

    with op.batch_alter_table("training_runs", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_training_runs_ticker"))
        batch_op.drop_index(batch_op.f("ix_training_runs_status"))
        batch_op.drop_index(batch_op.f("ix_training_runs_id"))
        batch_op.drop_index(batch_op.f("ix_training_runs_created_at"))
    op.drop_table("training_runs")
