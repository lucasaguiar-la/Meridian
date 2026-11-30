from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import Text, cast, func, select
from sqlalchemy.orm import Session

from api.dependencies import get_db
from api.schemas.signal import (
    SignalGrowthOut,
    SignalGrowthSeriesOut,
    SignalListMeta,
    SignalListOut,
    SignalOut,
    SignalSourceOut,
    TrendingOut,
)
from collector.signals.base import SignalType
from collector.signals.pipeline import collect_signals
from collector.signals.registry import list_sources
from config.settings import settings
from core.signal_growth import week_start, weekly_growth
from core.market_demand import compute_demand, market_config_from_settings
from core.signal_scoring import ScoringConfig, SignalPoint, blend_demand, score_topics
from db.market_queries import latest_readings
from db.models import SignalRecord, SignalSnapshot

router = APIRouter(prefix="/signals", tags=["signals"])


@router.get("", response_model=SignalListOut)
def list_signals(
    source: Optional[str] = Query(None, description="Filter by source name"),
    signal_type: Optional[SignalType] = Query(None, alias="type"),
    tag: Optional[str] = Query(None, description="Filter by tag (exact, case-insensitive)"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
) -> SignalListOut:
    stmt = select(SignalRecord)
    if source:
        stmt = stmt.where(SignalRecord.source == source)
    if signal_type:
        stmt = stmt.where(SignalRecord.signal_type == signal_type.value)
    if tag:
        # tags is a JSON list; match the quoted element in its text form so the
        # same query works on Postgres and SQLite.
        stmt = stmt.where(
            func.lower(cast(SignalRecord.tags, Text)).contains(
                f'"{tag.lower()}"', autoescape=True
            )
        )

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(SignalRecord.published_at.desc(), SignalRecord.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    return SignalListOut(
        data=[SignalOut.model_validate(r) for r in rows],
        meta=SignalListMeta(total=total, limit=limit, offset=offset),
    )


@router.get("/sources", response_model=list[SignalSourceOut])
def signal_sources() -> list[dict]:
    return list_sources()


@router.get("/growth", response_model=SignalGrowthOut)
def signal_growth(
    topic: str = Query(..., min_length=1, description="Theme, e.g. a language such as python"),
    source: Optional[str] = Query(None),
    signal_type: Optional[SignalType] = Query(None, alias="type"),
    weeks: int = Query(8, ge=1, le=52),
    db: Session = Depends(get_db),
) -> SignalGrowthOut:
    """Weekly growth of a topic, one series per source (metrics differ by source)."""
    topic = topic.strip().lower()
    today = datetime.now(timezone.utc).date()
    since = week_start(today) - timedelta(weeks=weeks - 1)

    stmt = (
        select(
            SignalSnapshot.signal_id,
            SignalSnapshot.snapshot_date,
            SignalSnapshot.metric,
            SignalRecord.source,
            SignalRecord.signal_type,
            SignalRecord.metric_label,
        )
        .join(SignalRecord, SignalRecord.id == SignalSnapshot.signal_id)
        .where(SignalSnapshot.topic == topic, SignalSnapshot.snapshot_date >= since)
    )
    if source:
        stmt = stmt.where(SignalRecord.source == source)
    if signal_type:
        stmt = stmt.where(SignalRecord.signal_type == signal_type.value)

    by_source: dict[str, dict] = {}
    for row in db.execute(stmt):
        entry = by_source.setdefault(
            row.source,
            {"type": row.signal_type, "metric_label": row.metric_label, "rows": []},
        )
        entry["rows"].append((row.signal_id, row.snapshot_date, row.metric))

    series = [
        SignalGrowthSeriesOut(
            source=name,
            type=entry["type"],
            metric_label=entry["metric_label"],
            points=weekly_growth(entry["rows"], weeks, today),
        )
        for name, entry in sorted(by_source.items())
    ]
    return SignalGrowthOut(topic=topic, weeks=weeks, series=series)


@router.get("/trending", response_model=TrendingOut)
def trending_topics(
    window_days: int = Query(7, ge=1, le=90, description="Time window of the percentiles"),
    limit: int = Query(20, ge=1, le=200),
    trending_only: bool = Query(False, description="Only topics backed by enough sources"),
    signal_type: Optional[SignalType] = Query(None, alias="type"),
    db: Session = Depends(get_db),
) -> TrendingOut:
    """Topics ranked across sources.

    Each metric becomes a percentile inside its own source and window, decays
    with the signal's age, and a topic is `trending` only when at least
    `SIGNALS_TRENDING_MIN_SOURCES` independent sources back it. The final
    `score` mixes in the stack's job-market demand with a small weight.
    """
    now = datetime.now(timezone.utc)
    since = now.date() - timedelta(days=window_days - 1)

    stmt = (
        select(
            SignalSnapshot.signal_id,
            SignalSnapshot.topic,
            SignalSnapshot.snapshot_date,
            SignalSnapshot.metric,
            SignalRecord.source,
            SignalRecord.signal_type,
            SignalRecord.title,
            SignalRecord.url,
            SignalRecord.metric_label,
            SignalRecord.published_at,
        )
        .join(SignalRecord, SignalRecord.id == SignalSnapshot.signal_id)
        .where(SignalSnapshot.snapshot_date >= since)
    )
    if signal_type:
        stmt = stmt.where(SignalRecord.signal_type == signal_type.value)

    # Keep each (signal, topic) at its latest snapshot inside the window.
    latest: dict[tuple[int, str], object] = {}
    for row in db.execute(stmt):
        key = (row.signal_id, row.topic)
        if key not in latest or row.snapshot_date >= latest[key].snapshot_date:
            latest[key] = row

    points = [
        SignalPoint(
            signal_id=r.signal_id,
            source=r.source,
            signal_type=r.signal_type,
            topic=r.topic,
            title=r.title,
            url=r.url,
            metric=r.metric,
            metric_label=r.metric_label,
            published_at=r.published_at,
        )
        for r in latest.values()
    ]
    result = score_topics(
        points,
        now,
        ScoringConfig(
            half_life_days=settings.signals_decay_half_life_days,
            min_sources=settings.signals_trending_min_sources,
            min_percentile=settings.signals_trending_min_percentile,
            top_n=settings.signals_trending_top_n,
            min_sample=settings.signals_percentile_min_sample,
        ),
    )
    # Stacks are the topics. Demand only reorders: it never makes a topic trending.
    demand = compute_demand(latest_readings(db), market_config_from_settings(settings))["stacks"]
    topics = blend_demand(
        result["topics"],
        {lang: info["demand_score"] for lang, info in demand.items()},
        settings.signals_demand_weight,
    )
    if trending_only:
        topics = [t for t in topics if t["trending"]]
    return TrendingOut(
        window_days=window_days,
        generated_at=now,
        demand_weight=settings.signals_demand_weight,
        sources_scored=result["sources_scored"],
        sources_skipped=result["sources_skipped"],
        data=topics[:limit],
    )


@router.post("/collect")
def collect_now() -> dict:
    """Run the enabled sources right now and return the per-source result."""
    return {"data": collect_signals()}
