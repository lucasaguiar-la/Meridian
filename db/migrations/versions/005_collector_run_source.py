"""collector runs per source

Revision ID: 005
Revises: 004
Create Date: 2026-12-02

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "005"
down_revision: Union[str, None] = "004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Existing rows were all written by the GitHub pipeline, hence the default.
    op.add_column(
        "collector_runs",
        sa.Column("source", sa.String(32), nullable=False, server_default="github"),
    )
    op.add_column("collector_runs", sa.Column("items_collected", sa.Integer(), nullable=True))
    op.create_index("ix_collector_runs_source_started", "collector_runs", ["source", "started_at"])


def downgrade() -> None:
    op.drop_index("ix_collector_runs_source_started", table_name="collector_runs")
    op.drop_column("collector_runs", "items_collected")
    op.drop_column("collector_runs", "source")
