from typing import Optional, Literal
from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from api.dependencies import get_db
from api.schemas.market import LanguageMarketOut, MarketSnapshotOut
from api.schemas.repository import RepositoryOut, RepositoryListOut, RepositoryListMeta, SnapshotOut
from config.settings import settings
from core.market_demand import compute_demand, market_config_from_settings
from db.market_queries import latest_readings
from db.models import JobMarketSnapshot, Repository, RepositorySnapshot

router = APIRouter(prefix="/languages", tags=["languages"])


@router.get("")
def list_languages(db: Session = Depends(get_db)) -> dict:
    # Latest job market snapshot per (language, source), summed across sources,
    # so each language gets a single open_positions_count alongside repository_count.
    latest_market_subq = (
        select(
            JobMarketSnapshot.language,
            JobMarketSnapshot.source,
            func.max(JobMarketSnapshot.snapshot_date).label("max_date"),
        )
        .group_by(JobMarketSnapshot.language, JobMarketSnapshot.source)
        .subquery("latest_market")
    )

    market_totals_subq = (
        select(
            JobMarketSnapshot.language,
            func.sum(JobMarketSnapshot.open_positions_count).label("open_positions_count"),
        )
        .join(
            latest_market_subq,
            (JobMarketSnapshot.language == latest_market_subq.c.language)
            & (JobMarketSnapshot.source == latest_market_subq.c.source)
            & (JobMarketSnapshot.snapshot_date == latest_market_subq.c.max_date),
        )
        .group_by(JobMarketSnapshot.language)
        .subquery("market_totals")
    )

    rows = db.execute(
        select(
            Repository.language,
            func.count(Repository.id).label("count"),
            market_totals_subq.c.open_positions_count,
        )
        .outerjoin(
            market_totals_subq,
            func.lower(Repository.language) == market_totals_subq.c.language,
        )
        .where(Repository.language.isnot(None))
        .group_by(Repository.language, market_totals_subq.c.open_positions_count)
        .order_by(func.count(Repository.id).desc())
    ).all()
    # `open_positions_count` is the raw sum across sources (scales differ);
    # `demand_score` is the comparable 0-1 figure.
    demand = compute_demand(latest_readings(db), market_config_from_settings(settings))["stacks"]
    return {
        "data": [
            {
                "language": r.language,
                "repository_count": r.count,
                "open_positions_count": r.open_positions_count,
                "demand_score": (demand.get(r.language.lower()) or {}).get("demand_score"),
            }
            for r in rows
        ]
    }


@router.get("/{language}/ranking", response_model=RepositoryListOut)
def language_ranking(
    language: str,
    metric: Literal["stars", "engagement", "growth"] = "stars",
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    lang = language.lower()

    sort_column = {
        "stars": RepositorySnapshot.stars_count,
        "engagement": RepositorySnapshot.engagement_score,
        "growth": RepositorySnapshot.stars_delta_30d,
    }[metric]
    # Ties broken by id so pages stay stable between requests.
    order_by = (sort_column.desc().nullslast(), Repository.id)

    # Latest snapshot per repository using a subquery
    latest_subq = (
        select(
            RepositorySnapshot.repository_id,
            func.max(RepositorySnapshot.snapshot_date).label("max_date"),
        )
        .group_by(RepositorySnapshot.repository_id)
        .subquery("latest")
    )

    stmt = (
        select(Repository, RepositorySnapshot)
        .join(
            latest_subq,
            Repository.id == latest_subq.c.repository_id,
        )
        .join(
            RepositorySnapshot,
            (RepositorySnapshot.repository_id == latest_subq.c.repository_id)
            & (RepositorySnapshot.snapshot_date == latest_subq.c.max_date),
        )
        .where(func.lower(Repository.language) == lang)
        .order_by(*order_by)
        .offset(offset)
        .limit(limit)
    )

    count_stmt = (
        select(func.count(Repository.id))
        .join(latest_subq, Repository.id == latest_subq.c.repository_id)
        .where(func.lower(Repository.language) == lang)
    )

    rows = db.execute(stmt).all()
    total = db.scalar(count_stmt) or 0

    if not rows and offset == 0:
        raise HTTPException(status_code=404, detail=f"No data found for language: {language}")

    items = []
    for repo, snapshot in rows:
        repo_out = RepositoryOut.model_validate(repo)
        repo_out.latest_snapshot = SnapshotOut.model_validate(snapshot)
        items.append(repo_out)

    return RepositoryListOut(
        data=items,
        meta=RepositoryListMeta(total=total, language=lang, limit=limit, offset=offset),
    )


@router.get("/{language}/market", response_model=LanguageMarketOut)
def language_market(language: str, db: Session = Depends(get_db)):
    """Latest job market snapshot(s) for a language, one per collected source (e.g. Adzuna)."""
    lang = language.lower()

    latest_subq = (
        select(
            JobMarketSnapshot.source,
            func.max(JobMarketSnapshot.snapshot_date).label("max_date"),
        )
        .where(func.lower(JobMarketSnapshot.language) == lang)
        .group_by(JobMarketSnapshot.source)
        .subquery("latest_market")
    )

    stmt = (
        select(JobMarketSnapshot)
        .join(
            latest_subq,
            (JobMarketSnapshot.source == latest_subq.c.source)
            & (JobMarketSnapshot.snapshot_date == latest_subq.c.max_date),
        )
        .where(func.lower(JobMarketSnapshot.language) == lang)
    )

    rows = db.scalars(stmt).all()
    if not rows:
        raise HTTPException(
            status_code=404, detail=f"No market data found for language: {language}"
        )

    return LanguageMarketOut(
        language=lang,
        data=[MarketSnapshotOut.model_validate(r) for r in rows],
    )
