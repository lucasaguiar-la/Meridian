"""signals

Revision ID: 003
Revises: 002
Create Date: 2026-11-26

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "003"
down_revision: Union[str, None] = "002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "signals",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("signal_type", sa.String(16), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("url", sa.String(1024), nullable=False),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("metric", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("metric_label", sa.String(16), nullable=False, server_default=""),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("collected_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source", "url", name="uq_signal_source_url"),
    )
    op.create_index("ix_signals_type_published", "signals", ["signal_type", "published_at"])
    op.create_index("ix_signals_source", "signals", ["source"])


def downgrade() -> None:
    op.drop_index("ix_signals_source", table_name="signals")
    op.drop_index("ix_signals_type_published", table_name="signals")
    op.drop_table("signals")
