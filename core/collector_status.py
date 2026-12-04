from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from config.settings import Settings, settings as default_settings
from db.models import CollectorRun

# (source, interval setting) for every source the collector can run.
SOURCES = [
    ("github", "collect_interval_hours"),
    ("adzuna", "market_collect_interval_hours"),
    ("remoteok", "market_collect_interval_hours"),
    ("signals:github", "signals_collect_interval_hours"),
    ("signals:github_issues", "signals_collect_interval_hours"),
    ("signals:stackoverflow", "signals_collect_interval_hours"),
    ("signals:hackernews", "signals_collect_interval_hours"),
    ("signals:devto", "signals_collect_interval_hours"),
    ("signals:reddit", "signals_collect_interval_hours"),
]

SUCCESS_STATUSES = ("success", "partial")


def _aware(value: Optional[datetime]) -> Optional[datetime]:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def is_enabled(source: str, cfg: Settings) -> bool:
    if source.startswith("signals:"):
        return bool(getattr(cfg, f"signals_{source.split(':', 1)[1]}_enabled", False))
    if source == "adzuna":
        return bool(cfg.adzuna_app_id and cfg.adzuna_app_key)
    return True


def is_overdue(last_started_at: datetime, last_status: str, interval_hours: int, now: datetime) -> bool:
    """True when a source should already have run again.

    Allows max(30 min, 25% of the interval) of slack, since the next-run time is
    only an estimate. A run still in progress is never overdue.
    """
    if last_status == "running":
        return False
    interval = timedelta(hours=interval_hours)
    tolerance = max(timedelta(minutes=30), interval * 0.25)
    return now > last_started_at + interval + tolerance


def get_sources_status(
    db: Session, now: Optional[datetime] = None, cfg: Optional[Settings] = None
) -> list[dict]:
    """Latest run, last success and estimated next run for each source.

    The API and the collector are separate processes, so the next run is an
    estimate (last start + interval), not read from the scheduler itself.
    """
    now = now or datetime.now(timezone.utc)
    cfg = cfg or default_settings
    result = []

    for source, interval_attr in SOURCES:
        interval_hours = int(getattr(cfg, interval_attr))
        enabled = is_enabled(source, cfg)

        last = db.scalar(
            select(CollectorRun)
            .where(CollectorRun.source == source)
            .order_by(CollectorRun.started_at.desc(), CollectorRun.id.desc())
            .limit(1)
        )
        last_success_at = db.scalar(
            select(func.max(CollectorRun.finished_at)).where(
                CollectorRun.source == source, CollectorRun.status.in_(SUCCESS_STATUSES)
            )
        )

        entry = {
            "source": source,
            "enabled": enabled,
            "interval_hours": interval_hours,
            "status": "never_run",
            "last_run": None,
            "last_success_at": _aware(last_success_at),
            "next_run_estimate": None,
            "overdue": False,
        }
        if last is not None:
            started_at = _aware(last.started_at)
            entry.update(
                status=last.status,
                last_run={
                    "started_at": last.started_at,
                    "finished_at": last.finished_at,
                    "status": last.status,
                    "items_collected": last.items_collected,
                    "error_message": last.error_message,
                    "language": last.language,
                },
                next_run_estimate=started_at + timedelta(hours=interval_hours),
                overdue=enabled and is_overdue(started_at, last.status, interval_hours, now),
            )
        result.append(entry)
    return result
