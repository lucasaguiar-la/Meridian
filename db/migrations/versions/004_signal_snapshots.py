"""signal snapshots (history)

Revision ID: 004
Revises: 003
Create Date: 2026-12-01

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "004"
down_revision: Union[str, None] = "003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "signal_snapshots",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("signal_id", sa.BigInteger(), nullable=False),
        sa.Column("topic", sa.String(100), nullable=False),
        sa.Column("snapshot_date", sa.Date(), nullable=False),
        sa.Column("metric", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("collected_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["signal_id"], ["signals.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("signal_id", "topic", "snapshot_date", name="uq_signal_snapshot_per_day"),
    )
    op.create_index("ix_signal_snapshots_topic_date", "signal_snapshots", ["topic", "snapshot_date"])
    op.create_index("ix_signal_snapshots_signal_id", "signal_snapshots", ["signal_id"])


def downgrade() -> None:
    op.drop_index("ix_signal_snapshots_signal_id", table_name="signal_snapshots")
    op.drop_index("ix_signal_snapshots_topic_date", table_name="signal_snapshots")
    op.drop_table("signal_snapshots")
