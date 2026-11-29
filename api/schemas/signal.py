from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class SignalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    source: str
    type: str = Field(validation_alias="signal_type")
    title: str
    url: str
    tags: list[str]
    metric: int
    metric_label: str
    published_at: datetime


class SignalListMeta(BaseModel):
    total: int
    limit: int
    offset: int


class SignalListOut(BaseModel):
    data: list[SignalOut]
    meta: SignalListMeta


class SignalSourceOut(BaseModel):
    name: str
    type: str
    enabled: bool
    configured: bool


class SignalGrowthPointOut(BaseModel):
    week_start: date
    partial: bool
    signal_count: int
    metric_total: int
    signal_count_change_pct: Optional[float] = None
    metric_total_change_pct: Optional[float] = None


class SignalGrowthSeriesOut(BaseModel):
    source: str
    type: str
    metric_label: str
    points: list[SignalGrowthPointOut]


class SignalGrowthOut(BaseModel):
    topic: str
    weeks: int
    series: list[SignalGrowthSeriesOut]
