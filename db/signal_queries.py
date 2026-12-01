from datetime import date
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from db.models import SignalRecord, SignalSnapshot


def window_series(
    db: Session,
    since: date,
    signal_type: Optional[str] = None,
    topic: Optional[str] = None,
    sources: Optional[list[str]] = None,
) -> dict[tuple[int, str], dict]:
    """Snapshots since `since`, grouped per (signal, topic).

    Each value is {"latest": <row of the newest snapshot>, "points": [(date, metric)]}.
    """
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
            SignalRecord.tags,
            SignalRecord.metric_label,
            SignalRecord.published_at,
        )
        .join(SignalRecord, SignalRecord.id == SignalSnapshot.signal_id)
        .where(SignalSnapshot.snapshot_date >= since)
    )
    if signal_type:
        stmt = stmt.where(SignalRecord.signal_type == signal_type)
    if topic:
        stmt = stmt.where(SignalSnapshot.topic == topic)
    if sources is not None:
        stmt = stmt.where(SignalRecord.source.in_(sources))

    series: dict[tuple[int, str], dict] = {}
    for row in db.execute(stmt):
        entry = series.setdefault((row.signal_id, row.topic), {"latest": row, "points": []})
        entry["points"].append((row.snapshot_date, row.metric))
        if row.snapshot_date >= entry["latest"].snapshot_date:
            entry["latest"] = row
    return series
