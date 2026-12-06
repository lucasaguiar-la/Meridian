"""Free-space check: how crowded is a keyword on GitHub?

Counts the repositories that mention a keyword (name, description or topics)
and keeps the biggest one by stars, both among all of them and among the
"active" ones (not archived, pushed recently). Callable from code, so the idea
recommender can use it without going through the API; the API wraps it in
`POST /signals/free-space`.

GitHub matches loose terms, so the counts are approximate. They are for
comparing keywords and watching one change over time, not absolute numbers.
"""
import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from collector.github_client import GitHubClient, build_keyword_query, normalize_keyword
from config.settings import settings
from db.models import KeywordCheck

logger = logging.getLogger("meridian.free_space")


@dataclass(frozen=True)
class Competitor:
    full_name: str
    url: str
    stars: int
    pushed_at: Optional[datetime]


@dataclass(frozen=True)
class FreeSpaceResult:
    keyword: str
    checked_at: datetime
    active_days: int
    total_repos: int
    active_repos: int
    top: Optional[Competitor]  # most starred, active or not
    top_active: Optional[Competitor]
    cached: bool = False


def _aware(value: Optional[datetime]) -> Optional[datetime]:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _competitor(result: dict) -> Optional[Competitor]:
    items = result.get("items") or []
    if not items:
        return None
    item = items[0]
    pushed = item.get("pushed_at")
    return Competitor(
        full_name=item["full_name"],
        url=item["html_url"],
        stars=int(item.get("stargazers_count") or 0),
        pushed_at=datetime.fromisoformat(pushed.replace("Z", "+00:00")) if pushed else None,
    )


def _from_row(row: KeywordCheck, cached: bool) -> FreeSpaceResult:
    def competitor(prefix: str) -> Optional[Competitor]:
        name = getattr(row, f"{prefix}_name")
        if name is None:
            return None
        return Competitor(
            full_name=name,
            url=getattr(row, f"{prefix}_url"),
            stars=getattr(row, f"{prefix}_stars") or 0,
            pushed_at=_aware(getattr(row, f"{prefix}_pushed_at")),
        )

    return FreeSpaceResult(
        keyword=row.keyword,
        checked_at=_aware(row.checked_at),
        active_days=row.active_days,
        total_repos=row.total_repos,
        active_repos=row.active_repos,
        top=competitor("top"),
        top_active=competitor("top_active"),
        cached=cached,
    )


def result_from_row(row: KeywordCheck) -> FreeSpaceResult:
    """A stored check as a result, for listing the history.

    `cached` stays False: it only means "this answer reused a stored check", which
    is a property of a `check_free_space` call, not of a history entry.
    """
    return _from_row(row, cached=False)


def check_free_space(
    db: Session,
    keyword: str,
    *,
    client: Optional[GitHubClient] = None,
    refresh: bool = False,
    now: Optional[datetime] = None,
) -> FreeSpaceResult:
    """Check a keyword, reusing a stored result younger than FREE_SPACE_CACHE_HOURS.

    Costs two GitHub searches when it isn't answered from the stored result.
    Stores the result (one row per keyword per day) and commits. Raises
    `ValueError` for an unusable keyword and lets GitHub errors
    (`RateLimitError`, `requests.RequestException`) through.
    """
    keyword = normalize_keyword(keyword)
    now = now or datetime.now(timezone.utc)
    active_days = settings.free_space_active_days

    last = db.scalar(
        select(KeywordCheck)
        .where(KeywordCheck.keyword == keyword)
        .order_by(KeywordCheck.checked_at.desc())
        .limit(1)
    )
    if (
        last is not None
        and not refresh
        and last.active_days == active_days
        and now - _aware(last.checked_at) < timedelta(hours=settings.free_space_cache_hours)
    ):
        return _from_row(last, cached=True)

    client = client or GitHubClient()
    everything = client.search_repositories_by_query(build_keyword_query(keyword))
    active = client.search_repositories_by_query(
        build_keyword_query(keyword, active_since=now.date() - timedelta(days=active_days))
    )
    result = FreeSpaceResult(
        keyword=keyword,
        checked_at=now,
        active_days=active_days,
        total_repos=int(everything.get("total_count") or 0),
        active_repos=int(active.get("total_count") or 0),
        top=_competitor(everything),
        top_active=_competitor(active),
    )
    _store(db, result, now.date())
    logger.info(
        "Free-space check for %r: %d repositories, %d active", keyword,
        result.total_repos, result.active_repos,
    )
    return result


def _store(db: Session, result: FreeSpaceResult, check_date: date) -> None:
    """Insert today's row, or rewrite it when the keyword was already checked today."""
    row = db.scalar(
        select(KeywordCheck).where(
            KeywordCheck.keyword == result.keyword, KeywordCheck.check_date == check_date
        )
    )
    if row is None:
        row = KeywordCheck(keyword=result.keyword, check_date=check_date)
        db.add(row)
    row.checked_at = result.checked_at
    row.active_days = result.active_days
    row.total_repos = result.total_repos
    row.active_repos = result.active_repos
    for prefix, competitor in (("top", result.top), ("top_active", result.top_active)):
        setattr(row, f"{prefix}_name", competitor.full_name if competitor else None)
        setattr(row, f"{prefix}_url", competitor.url if competitor else None)
        setattr(row, f"{prefix}_stars", competitor.stars if competitor else None)
        setattr(row, f"{prefix}_pushed_at", competitor.pushed_at if competitor else None)
    db.commit()
