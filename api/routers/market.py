from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from api.dependencies import get_db
from api.schemas.market import DemandOut
from config.settings import settings
from core.market_demand import compute_demand, market_config_from_settings
from db.market_queries import latest_readings

router = APIRouter(prefix="/market", tags=["market"])


@router.get("/demand", response_model=DemandOut)
def market_demand(db: Session = Depends(get_db)) -> DemandOut:
    """Job-market demand per stack, comparable across sources.

    Each source's open-posting counts become a percentile among stacks inside
    that source; sources are averaged with weights (RemoteOK weighs less and
    needs a minimum sample). `demand_score` is null when no source is usable.
    """
    result = compute_demand(latest_readings(db), market_config_from_settings(settings))
    stacks = [
        {"language": lang, **info}
        for lang, info in result["stacks"].items()
    ]
    # Highest demand first; stacks without a score go last.
    stacks.sort(
        key=lambda s: (s["demand_score"] is None, -(s["demand_score"] or 0), s["language"])
    )
    return DemandOut(
        generated_at=datetime.now(timezone.utc),
        sources=result["sources"],
        data=stacks,
    )
