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


class TrendingTopSignalOut(BaseModel):
    title: str
    url: str
    percentile: float
    decay_weight: float
    metric: int
    metric_label: str


class TrendingSourceOut(BaseModel):
    source: str
    type: str
    score: float
    signal_count: int
    corroborates: bool
    top_signal: TrendingTopSignalOut


class TrendingTopicOut(BaseModel):
    topic: str
    score: float  # final: signal_score mixed with demand_score by `demand_weight`
    signal_score: float
    demand_score: Optional[float] = None
    trending: bool
    source_count: int  # sources that corroborate the topic
    sources: list[TrendingSourceOut]


class TrendingSkippedSourceOut(BaseModel):
    source: str
    reason: str
    signal_count: int
    min_sample: int


class TrendingOut(BaseModel):
    window_days: int
    generated_at: datetime
    demand_weight: float
    sources_scored: list[str]
    sources_skipped: list[TrendingSkippedSourceOut]
    data: list[TrendingTopicOut]
