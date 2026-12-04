"""signal engagement counts

Revision ID: 006
Revises: 005
Create Date: 2026-12-04

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "006"
down_revision: Union[str, None] = "005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # NULL means the source has no such number, so there is nothing to backfill.
    op.add_column("signals", sa.Column("reactions_total", sa.Integer(), nullable=True))
    op.add_column("signals", sa.Column("comments_count", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("signals", "comments_count")
    op.drop_column("signals", "reactions_total")
