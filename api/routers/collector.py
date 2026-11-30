from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.dependencies import get_db
from core.collector_status import get_sources_status
from db.models import CollectorRun

router = APIRouter(prefix="/collector", tags=["system"])


@router.get("/status")
def collector_status(db: Session = Depends(get_db)) -> dict:
    """Collector health: `last_run` is the latest GitHub run (kept for the
    frontend); `sources` has one entry per source with its latest run, last
    success, estimated next run and whether it is overdue."""
    sources = get_sources_status(db)

    last_run = db.scalar(
        select(CollectorRun)
        .where(CollectorRun.source == "github")
        .order_by(CollectorRun.started_at.desc(), CollectorRun.id.desc())
        .limit(1)
    )
    if not last_run:
        return {"last_run": None, "status": "never_run", "sources": sources}
    return {
        "last_run": {
            "started_at": last_run.started_at,
            "finished_at": last_run.finished_at,
            "language": last_run.language,
            "status": last_run.status,
            "repos_collected": last_run.repos_collected,
        },
        "sources": sources,
    }
