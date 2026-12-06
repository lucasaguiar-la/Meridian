import logging
from typing import Optional

import requests
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.dependencies import get_db
from api.schemas.free_space import FreeSpaceListOut, FreeSpaceOut, FreeSpaceRequest
from api.security import require_admin
from collector.free_space import check_free_space, result_from_row
from collector.github_client import RateLimitError, normalize_keyword
from db.models import KeywordCheck

logger = logging.getLogger("meridian.api")

router = APIRouter(prefix="/signals/free-space", tags=["signals"])


@router.post("", response_model=FreeSpaceOut, dependencies=[Depends(require_admin)])
def run_free_space_check(body: FreeSpaceRequest, db: Session = Depends(get_db)) -> FreeSpaceOut:
    """Count the repositories that already cover a keyword and find the biggest one.

    Needs the `X-Admin-Token` header. Each check spends two GitHub searches, so
    a result younger than `FREE_SPACE_CACHE_HOURS` is returned as is (`cached`)
    unless `refresh` is true.
    """
    try:
        result = check_free_space(db, body.keyword, refresh=body.refresh)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except RateLimitError:
        raise HTTPException(
            429, "GitHub's search quota is exhausted; try again in a minute.",
            headers={"Retry-After": "60"},
        )
    except requests.RequestException as exc:
        logger.warning("Free-space check failed: %s", exc)
        raise HTTPException(502, f"GitHub request failed: {exc}")
    return FreeSpaceOut.model_validate(result)


@router.get("", response_model=FreeSpaceListOut)
def free_space_history(
    keyword: Optional[str] = Query(None, description="Only this keyword"),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> FreeSpaceListOut:
    """Stored checks, newest first (one per keyword per day)."""
    stmt = select(KeywordCheck)
    if keyword:
        try:
            stmt = stmt.where(KeywordCheck.keyword == normalize_keyword(keyword))
        except ValueError as exc:
            raise HTTPException(422, str(exc))
    rows = db.scalars(
        stmt.order_by(KeywordCheck.checked_at.desc(), KeywordCheck.id.desc()).limit(limit)
    ).all()
    return FreeSpaceListOut(data=[FreeSpaceOut.model_validate(result_from_row(r)) for r in rows])
