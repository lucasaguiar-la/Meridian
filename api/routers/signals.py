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
)
from collector.signals.base import SignalType
from collector.signals.pipeline import collect_signals
from collector.signals.registry import list_sources
from core.signal_growth import week_start, weekly_growth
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


@router.post("/collect")
def collect_now() -> dict:
    """Run the enabled sources right now and return the per-source result."""
    return {"data": collect_signals()}
