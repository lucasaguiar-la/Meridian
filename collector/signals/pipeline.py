import logging
from dataclasses import replace
from datetime import date, datetime, timezone
from typing import Optional, Sequence

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from collector.languages import get_active_languages
from collector.run_tracker import finish_run, record_skipped, start_run
from collector.signals.base import Signal, SignalSource
from collector.signals.registry import build_enabled_sources
from config.settings import settings
from db.models import SignalRecord, SignalSnapshot
from db.session import SessionLocal

logger = logging.getLogger("meridian.signals")

MAX_URL_LENGTH = 1024


def _max_known(a: Optional[int], b: Optional[int]) -> Optional[int]:
    """The larger of two counts, where None means unknown."""
    return max((v for v in (a, b) if v is not None), default=None)


def merge_signals(signals: Sequence[Signal]) -> list[Signal]:
    """Collapse duplicates by (source, url), uniting their tags and themes.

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
        merged[key] = replace(
            existing,
            tags=tuple(dict.fromkeys([*existing.tags, *signal.tags])),
            themes=tuple(dict.fromkeys([*existing.themes, *signal.themes])),
            metric=max(existing.metric, signal.metric),
            reactions_total=_max_known(existing.reactions_total, signal.reactions_total),
            comments_count=_max_known(existing.comments_count, signal.comments_count),
        )
    return list(merged.values())


def _upsert_signals(db: Session, signals: Sequence[Signal]) -> dict[tuple[str, str], int]:
    """Upsert the signal registry; returns {(source, url): id} for the stored rows."""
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
                "themes": list(s.themes),
                "metric": s.metric,
                "metric_label": s.metric_label,
                "reactions_total": s.reactions_total,
                "comments_count": s.comments_count,
                "published_at": s.published_at,
            }
        )
    if not rows:
        return {}

    stmt = insert(SignalRecord).values(rows)
    stmt = stmt.on_conflict_do_update(
        constraint="uq_signal_source_url",
        set_={
            "title": stmt.excluded.title,
            "tags": stmt.excluded.tags,
            "themes": stmt.excluded.themes,
            "metric": stmt.excluded.metric,
            "metric_label": stmt.excluded.metric_label,
            "reactions_total": stmt.excluded.reactions_total,
            "comments_count": stmt.excluded.comments_count,
            # GitHub's date is `pushed_at`, which moves; the trending decay needs it fresh.
            "published_at": stmt.excluded.published_at,
            "collected_at": func.now(),
        },
    ).returning(SignalRecord.id, SignalRecord.source, SignalRecord.url)
    return {(r.source, r.url): r.id for r in db.execute(stmt)}


def build_snapshot_rows(
    raw: Sequence[Signal], ids: dict[tuple[str, str], int], snapshot_date: date
) -> list[dict]:
    """One row per (signal, topic) seen today.

    Built from the signals *before* merging, so the same item found under two
    topics yields two snapshots. Signals without a topic are not tracked.
    """
    rows: dict[tuple[int, str], dict] = {}
    for s in raw:
        signal_id = ids.get((s.source, s.url))
        if signal_id is None or not s.topic:
            continue
        rows[(signal_id, s.topic)] = {
            "signal_id": signal_id,
            "topic": s.topic,
            "snapshot_date": snapshot_date,
            "metric": s.metric,
        }
    return list(rows.values())


def _upsert_snapshots(db: Session, rows: Sequence[dict]) -> int:
    if not rows:
        return 0
    stmt = insert(SignalSnapshot).values(list(rows))
    stmt = stmt.on_conflict_do_update(
        constraint="uq_signal_snapshot_per_day",
        set_={"metric": stmt.excluded.metric, "collected_at": func.now()},
    )
    db.execute(stmt)
    return len(rows)


def store_signals(db: Session, raw: Sequence[Signal]) -> dict:
    """Store the registry rows and today's history snapshots."""
    merged = merge_signals(raw)
    ids = _upsert_signals(db, merged)
    today = datetime.now(timezone.utc).date()
    snapshots = _upsert_snapshots(db, build_snapshot_rows(raw, ids, today))
    return {"fetched": len(merged), "stored": len(ids), "snapshots": snapshots}


def collect_source(source: SignalSource, topics: Sequence[str], limit: int) -> dict:
    """Fetch and store one source. Never raises: errors come back in the dict."""
    base = {"source": source.name, "type": source.signal_type.value}
    run_id = start_run(f"signals:{source.name}")
    db: Session = SessionLocal()
    try:
        counts = store_signals(db, source.fetch(topics, limit))
        db.commit()
        logger.info(
            "Collected %d signals (%d snapshots) from %s",
            counts["stored"], counts["snapshots"], source.name,
        )
        # Topics that failed while others worked: stored what came, but say so.
        failures = list(getattr(source, "last_failures", None) or [])
        if failures:
            finish_run(
                run_id, "partial", items=counts["stored"],
                error=f"{len(failures)} of {len(topics)} topics failed: {failures[0]}",
            )
            return {**base, **counts, "failed_topics": failures}
        finish_run(run_id, "success", items=counts["stored"])
        return {**base, **counts}
    except Exception as exc:
        db.rollback()
        logger.warning("Signal collection failed for %s: %s", source.name, exc)
        finish_run(run_id, "error", error=str(exc))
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
        for item in skipped:
            record_skipped(f"signals:{item['source']}", item["skipped"])
    topics = list(topics) if topics is not None else get_active_languages()
    limit = limit_per_topic or settings.signals_per_topic

    for source in sources:
        results.append(collect_source(source, topics, limit))
    return results


def run_full_signal_collection() -> list[dict]:
    return collect_signals()
