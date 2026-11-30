from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel


class MarketSnapshotOut(BaseModel):
    source: str
    snapshot_date: date
    open_positions_count: int
    avg_salary: Optional[float] = None

    model_config = {"from_attributes": True}


class LanguageMarketOut(BaseModel):
    language: str
    data: list[MarketSnapshotOut]


class DemandSourceOut(BaseModel):
    source: str
    weight: float
    stacks: int
    total_postings: int
    used: bool
    reason: Optional[str] = None


class DemandStackSourceOut(BaseModel):
    source: str
    open_positions: int
    percentile: float
    weight: float
    used: bool
    reason: Optional[str] = None


class StackDemandOut(BaseModel):
    language: str
    demand_score: Optional[float] = None
    sources: list[DemandStackSourceOut]


class DemandOut(BaseModel):
    generated_at: datetime
    sources: list[DemandSourceOut]
    data: list[StackDemandOut]
