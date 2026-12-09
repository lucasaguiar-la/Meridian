"""normalize signal themes

Revision ID: 009
Revises: 008
Create Date: 2026-12-09

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

from collector.signals.themes import extract_themes

revision: str = "009"
down_revision: Union[str, None] = "008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# The sources whose tags are the item's own (repository topics, article and question tags).
THEMED_SOURCES = ("github", "devto", "stackoverflow")


def upgrade() -> None:
    # Migration 008 stored the raw tags minus the languages. Redo them from the
    # stored tags with the synonyms, the generic-tag list and the extra languages.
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
        {"row_id": row.id, "new_themes": list(extract_themes(row.tags or []))} for row in rows
    ]
    if updates:
        bind.execute(
            signals.update()
            .where(signals.c.id == sa.bindparam("row_id"))
            .values(themes=sa.bindparam("new_themes", type_=sa.JSON())),
            updates,
        )


def downgrade() -> None:
    # Nothing to undo: the previous themes are not kept, and 008 stays valid with these.
    pass
