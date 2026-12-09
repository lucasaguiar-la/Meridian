"""signal themes

Revision ID: 008
Revises: 007
Create Date: 2026-12-08

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

from collector.signals.themes import extract_themes

revision: str = "008"
down_revision: Union[str, None] = "007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# The sources whose tags are the item's own (repository topics, article and question tags).
THEMED_SOURCES = ("github", "devto", "stackoverflow")


def upgrade() -> None:
    op.add_column(
        "signals",
        sa.Column("themes", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    )

    # Backfill from the stored tags. For these sources they are the language
    # searched plus the item's own tags, so dropping the languages leaves the themes.
    signals = sa.table(
        "signals",
        sa.column("id", sa.BigInteger()),
        sa.column("source", sa.String()),
        sa.column("tags", sa.JSON()),
        sa.column("themes", sa.JSON()),
    )
    bind = op.get_bind()
    rows = bind.execute(
        sa.select(signals.c.id, signals.c.tags).where(signals.c.source.in_(THEMED_SOURCES))
    ).all()
    updates = [
        {"row_id": row.id, "new_themes": list(extract_themes(row.tags or []))}
        for row in rows
    ]
    updates = [u for u in updates if u["new_themes"]]
    if updates:
        bind.execute(
            signals.update()
            .where(signals.c.id == sa.bindparam("row_id"))
            .values(themes=sa.bindparam("new_themes", type_=sa.JSON())),
            updates,
        )


def downgrade() -> None:
    op.drop_column("signals", "themes")
