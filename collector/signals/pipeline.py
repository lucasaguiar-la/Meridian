import logging
from typing import Optional, Sequence

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from collector.languages import get_active_languages
from collector.signals.base import Signal, SignalSource
from collector.signals.registry import build_enabled_sources
from config.settings import settings
from db.models import SignalRecord
from db.session import SessionLocal

logger = logging.getLogger("meridian.signals")

MAX_URL_LENGTH = 1024


def merge_signals(signals: Sequence[Signal]) -> list[Signal]:
    """Collapse duplicates by (source, url), uniting their tags.

    The same item can come up for more than one topic; Postgres rejects an
    upsert that touches the same row twice, so the batch must be unique.
    """
    merged: dict[tuple[str, str], Signal] = {}
    for signal in signals:
        key = (signal.source, signal.url)
        existing = merged.get(key)
        if existing is None:
            merged[key] = signal
            continue
        tags = tuple(dict.fromkeys([*existing.tags, *signal.tags]))
        merged[key] = Signal(
            source=existing.source,
            type=existing.type,
            title=existing.title,
            url=existing.url,
            tags=tags,
            metric=max(existing.metric, signal.metric),
            metric_label=existing.metric_label,
            published_at=existing.published_at,
        )
    return list(merged.values())


def _upsert_signals(db: Session, signals: Sequence[Signal]) -> int:
    rows = []
    for s in signals:
        if len(s.url) > MAX_URL_LENGTH:
            logger.warning("Skipping signal with oversized URL from %s", s.source)
            continue
        rows.append(
            {
                "source": s.source,
                "signal_type": s.type.value,
                "title": s.title,
                "url": s.url,
                "tags": list(s.tags),
                "metric": s.metric,
                "metric_label": s.metric_label,
                "published_at": s.published_at,
            }
        )
    if not rows:
        return 0

    stmt = insert(SignalRecord).values(rows)
    stmt = stmt.on_conflict_do_update(
        constraint="uq_signal_source_url",
        set_={
            "title": stmt.excluded.title,
            "tags": stmt.excluded.tags,
            "metric": stmt.excluded.metric,
            "metric_label": stmt.excluded.metric_label,
            "collected_at": func.now(),
        },
    )
    db.execute(stmt)
    return len(rows)


def collect_source(source: SignalSource, topics: Sequence[str], limit: int) -> dict:
    """Fetch and store one source. Never raises: errors come back in the dict."""
    base = {"source": source.name, "type": source.signal_type.value}
    db: Session = SessionLocal()
    try:
        signals = merge_signals(source.fetch(topics, limit))
        stored = _upsert_signals(db, signals)
        db.commit()
        logger.info("Collected %d signals from %s", stored, source.name)
        return {**base, "fetched": len(signals), "stored": stored}
    except Exception as exc:
        db.rollback()
        logger.warning("Signal collection failed for %s: %s", source.name, exc)
        return {**base, "error": str(exc)}
    finally:
        db.close()


def collect_signals(
    sources: Optional[Sequence[SignalSource]] = None,
    topics: Optional[Sequence[str]] = None,
    limit_per_topic: Optional[int] = None,
) -> list[dict]:
    """Run the given sources (default: the enabled ones) over the given topics."""
    results: list[dict] = []
    if sources is None:
        sources, skipped = build_enabled_sources()
        results.extend(skipped)
    topics = list(topics) if topics is not None else get_active_languages()
    limit = limit_per_topic or settings.signals_per_topic

    for source in sources:
        results.append(collect_source(source, topics, limit))
    return results


def run_full_signal_collection() -> list[dict]:
    return collect_signals()
