"""Records one `collector_runs` row per source execution.

Tracking is best-effort: a failure to write the row is logged and never
interrupts the collection itself. Each call uses its own short session so a
collection transaction that fails can't take the run record with it.
"""
import logging
from datetime import datetime, timezone
from typing import Callable, Optional, Sequence

from sqlalchemy import update

from db.models import CollectorRun
from db.session import SessionLocal

logger = logging.getLogger("meridian.collector")

MAX_ERROR_LENGTH = 2000


def start_run(source: str, language: Optional[str] = None) -> Optional[int]:
    try:
        db = SessionLocal()
        try:
            run = CollectorRun(source=source, language=language, status="running")
            db.add(run)
            db.commit()
            return run.id
        finally:
            db.close()
    except Exception as exc:
        logger.warning("Could not record start of run for %s: %s", source, exc)
        return None


def finish_run(
    run_id: Optional[int],
    status: str,
    items: Optional[int] = None,
    error: Optional[str] = None,
) -> None:
    if run_id is None:
        return
    try:
        db = SessionLocal()
        try:
            db.execute(
                update(CollectorRun)
                .where(CollectorRun.id == run_id)
                .values(
                    status=status,
                    items_collected=items,
                    error_message=error[:MAX_ERROR_LENGTH] if error else None,
                    finished_at=datetime.now(tz=timezone.utc),
                )
            )
            db.commit()
        finally:
            db.close()
    except Exception as exc:
        logger.warning("Could not record end of run %s: %s", run_id, exc)


def record_skipped(source: str, reason: str) -> None:
    finish_run(start_run(source), "skipped", items=0, error=reason)


def summarize(results: Sequence[dict]) -> tuple[str, int, Optional[str]]:
    """Reduce per-item results to (status, items stored, error message)."""
    ok = [r for r in results if "error" not in r and "skipped" not in r]
    failed = [r for r in results if "error" in r]
    skipped = [r for r in results if "skipped" in r]
    items = sum(r.get("stored", 1) for r in ok)

    if not results:
        return "success", 0, None
    if skipped and not ok and not failed:
        return "skipped", 0, skipped[0]["skipped"]
    if failed and not ok:
        return "error", 0, f"{len(failed)} of {len(results)} failed: {failed[0]['error']}"
    if failed:
        return "partial", items, f"{len(failed)} of {len(results)} failed: {failed[0]['error']}"
    return "success", items, None


def track_source(source: str, run_fn: Callable[[], list[dict]]) -> list[dict]:
    """Run `run_fn` (returns per-item result dicts) and record it as one run."""
    run_id = start_run(source)
    try:
        results = run_fn()
    except Exception as exc:
        finish_run(run_id, "error", error=str(exc))
        raise
    status, items, error = summarize(results)
    finish_run(run_id, status, items=items, error=error)
    return results


def mark_interrupted_runs() -> int:
    """Close runs left in `running` by a process that died. Returns how many."""
    try:
        db = SessionLocal()
        try:
            result = db.execute(
                update(CollectorRun)
                .where(CollectorRun.status == "running")
                .values(
                    status="error",
                    error_message="interrupted (collector restarted)",
                    finished_at=datetime.now(tz=timezone.utc),
                )
            )
            db.commit()
            count = result.rowcount or 0
            if count:
                logger.warning("Marked %d interrupted collector runs as error", count)
            return count
        finally:
            db.close()
    except Exception as exc:
        logger.warning("Could not clean up interrupted runs: %s", exc)
        return 0
