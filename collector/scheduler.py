import functools
import logging
import threading

from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_MISSED
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from collector.market_pipeline import run_full_market_collection
from collector.pipeline import run_full_collection
from collector.run_tracker import mark_interrupted_runs
from collector.report_generator import run_monthly_reports, run_weekly_reports
from collector.signals.pipeline import run_full_signal_collection
from collector.wait_for_db import wait_for_migrations
from config.settings import settings

logger = logging.getLogger("meridian.scheduler")

# The repository collection and the signals collection share the GitHub token.
# APScheduler runs jobs in parallel threads and both fire on the same schedule,
# so without this they burst searches together and trip GitHub's secondary limit.
_github_jobs_lock = threading.Lock()


def github_exclusive(fn):
    """Run `fn` only when no other GitHub job is running (waits its turn)."""

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        if not _github_jobs_lock.acquire(blocking=False):
            logger.info("%s waiting for another GitHub job to finish", fn.__name__)
            _github_jobs_lock.acquire()
        try:
            return fn(*args, **kwargs)
        finally:
            _github_jobs_lock.release()

    return wrapper


collect_repositories = github_exclusive(run_full_collection)
collect_signals_exclusive = github_exclusive(run_full_signal_collection)


def _log_job_event(event) -> None:
    if event.code == EVENT_JOB_MISSED:
        logger.warning("Scheduled job %s missed its run time", event.job_id)
    else:
        logger.error("Scheduled job %s failed: %s", event.job_id, event.exception)


def start():
    scheduler = BlockingScheduler(timezone="UTC")
    scheduler.add_listener(_log_job_event, EVENT_JOB_ERROR | EVENT_JOB_MISSED)

    scheduler.add_job(
        collect_repositories,
        trigger=IntervalTrigger(hours=settings.collect_interval_hours),
        id="full_collection",
        name="GitHub full collection",
        replace_existing=True,
        max_instances=1,
    )

    # Job market changes slower than GitHub stars, so a longer default interval
    # is enough (see settings.market_collect_interval_hours).
    scheduler.add_job(
        run_full_market_collection,
        trigger=IntervalTrigger(hours=settings.market_collect_interval_hours),
        id="full_market_collection",
        name="Job market collection (Adzuna + RemoteOK)",
        replace_existing=True,
        max_instances=1,
    )

    scheduler.add_job(
        collect_signals_exclusive,
        trigger=IntervalTrigger(hours=settings.signals_collect_interval_hours),
        id="full_signal_collection",
        name="Signals collection (enabled sources)",
        replace_existing=True,
        max_instances=1,
    )

    # Every Monday at 03:00 UTC
    scheduler.add_job(
        run_weekly_reports,
        trigger=CronTrigger(day_of_week="mon", hour=3, minute=0),
        id="weekly_reports",
        name="Weekly report generation",
        replace_existing=True,
        max_instances=1,
    )

    # Every 1st of the month at 04:00 UTC
    scheduler.add_job(
        run_monthly_reports,
        trigger=CronTrigger(day=1, hour=4, minute=0),
        id="monthly_reports",
        name="Monthly report generation",
        replace_existing=True,
        max_instances=1,
    )

    logger.info(
        "Scheduler started. GitHub collection every %d hours. "
        "Market collection every %d hours. Languages: %s",
        settings.collect_interval_hours,
        settings.market_collect_interval_hours,
        settings.languages,
    )

    # The api service runs `alembic upgrade head`; don't collect before it's done.
    if not wait_for_migrations():
        logger.error(
            "Migrations not applied; initial collections may fail until the next run."
        )

    # Runs left as "running" by a previous process that died mid-collection.
    mark_interrupted_runs()

    # Run immediately on startup so the first collection doesn't wait
    logger.info("Running initial collection on startup...")
    try:
        collect_repositories()
    except Exception as exc:
        logger.error("Initial collection failed: %s", exc)

    logger.info("Running initial market collection on startup...")
    try:
        run_full_market_collection()
    except Exception as exc:
        logger.error("Initial market collection failed: %s", exc)

    logger.info("Running initial signals collection on startup...")
    try:
        collect_signals_exclusive()
    except Exception as exc:
        logger.error("Initial signals collection failed: %s", exc)

    scheduler.start()


if __name__ == "__main__":
    from config.logger import setup_logging
    setup_logging("meridian.scheduler")
    start()
