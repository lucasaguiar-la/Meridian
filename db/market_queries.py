from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.market_demand import MarketReading
from db.models import JobMarketSnapshot


def latest_readings(db: Session) -> list[MarketReading]:
    """Latest snapshot of every (stack, source), with languages lower-cased."""
    latest = (
        select(
            JobMarketSnapshot.language,
            JobMarketSnapshot.source,
            func.max(JobMarketSnapshot.snapshot_date).label("max_date"),
        )
        .group_by(JobMarketSnapshot.language, JobMarketSnapshot.source)
        .subquery("latest_market")
    )
    rows = db.execute(
        select(
            JobMarketSnapshot.language,
            JobMarketSnapshot.source,
            JobMarketSnapshot.open_positions_count,
        ).join(
            latest,
            (JobMarketSnapshot.language == latest.c.language)
            & (JobMarketSnapshot.source == latest.c.source)
            & (JobMarketSnapshot.snapshot_date == latest.c.max_date),
        )
    ).all()
    return [MarketReading(r.language.lower(), r.source, r.open_positions_count) for r in rows]
