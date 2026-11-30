from sqlalchemy import func, select
from sqlalchemy.orm import Session

from db.models import Repository, RepositorySnapshot


def famous_full_names(db: Session, language: str, top_n: int) -> set[str]:
    """Lower-cased `owner/name` of the `top_n` most-starred repositories of a language.

    This is the "front page" the main collector already stores (its top
    `REPOS_PER_LANGUAGE` by stars), read from each repository's latest
    snapshot. The rising-repositories search uses it as a blocklist.
    """
    if top_n <= 0:
        return set()
    latest = (
        select(
            RepositorySnapshot.repository_id,
            func.max(RepositorySnapshot.snapshot_date).label("max_date"),
        )
        .group_by(RepositorySnapshot.repository_id)
        .subquery("latest")
    )
    rows = db.scalars(
        select(Repository.full_name)
        .join(latest, Repository.id == latest.c.repository_id)
        .join(
            RepositorySnapshot,
            (RepositorySnapshot.repository_id == latest.c.repository_id)
            & (RepositorySnapshot.snapshot_date == latest.c.max_date),
        )
        .where(func.lower(Repository.language) == language.lower())
        .order_by(RepositorySnapshot.stars_count.desc(), Repository.full_name)
        .limit(top_n)
    ).all()
    return {name.lower() for name in rows}
