"""keyword free-space checks

Revision ID: 007
Revises: 006
Create Date: 2026-12-06

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "007"
down_revision: Union[str, None] = "006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "keyword_checks",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("keyword", sa.String(100), nullable=False),
        sa.Column("check_date", sa.Date(), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("active_days", sa.Integer(), nullable=False),
        sa.Column("total_repos", sa.BigInteger(), nullable=False),
        sa.Column("active_repos", sa.BigInteger(), nullable=False),
        sa.Column("top_name", sa.String(200), nullable=True),
        sa.Column("top_url", sa.String(512), nullable=True),
        sa.Column("top_stars", sa.Integer(), nullable=True),
        sa.Column("top_pushed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("top_active_name", sa.String(200), nullable=True),
        sa.Column("top_active_url", sa.String(512), nullable=True),
        sa.Column("top_active_stars", sa.Integer(), nullable=True),
        sa.Column("top_active_pushed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("keyword", "check_date", name="uq_keyword_check_per_day"),
    )
    op.create_index(
        "ix_keyword_checks_keyword_checked", "keyword_checks", ["keyword", "checked_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_keyword_checks_keyword_checked", table_name="keyword_checks")
    op.drop_table("keyword_checks")
