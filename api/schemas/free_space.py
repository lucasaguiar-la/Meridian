from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class FreeSpaceRequest(BaseModel):
    keyword: str = Field(..., min_length=1, max_length=200)
    refresh: bool = Field(False, description="Ignore the stored result and ask GitHub again")


class CompetitorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    full_name: str
    url: str
    stars: int
    pushed_at: Optional[datetime] = None


class FreeSpaceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    keyword: str
    checked_at: datetime
    active_days: int  # "active" = not archived and pushed within this many days
    total_repos: int
    active_repos: int
    top: Optional[CompetitorOut] = None  # most starred, active or not
    top_active: Optional[CompetitorOut] = None
    cached: bool


class FreeSpaceListOut(BaseModel):
    data: list[FreeSpaceOut]
