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
    themes: list[str]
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


class PainSignalOut(BaseModel):
    source: str
    repository: str  # "owner/repo"
    title: str
    url: str
    tags: list[str]
    thumbs_up: int
    reactions_total: int  # every reaction, of any kind
    comments_count: int
    published_at: datetime  # when the issue was opened
    collected_at: datetime


class PainListMeta(BaseModel):
    total: int
    limit: int
    offset: int
    last_collected_at: Optional[datetime] = None


class PainListOut(BaseModel):
    data: list[PainSignalOut]
    meta: PainListMeta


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
    velocity_per_day: Optional[float] = None  # set when the source is ranked by growth speed


class TrendingSourceOut(BaseModel):
    source: str
    type: str
    score: float
    signal_count: int
    corroborates: bool
    basis: str  # "velocity" (growth per day) or "metric" (raw number)
    top_signal: TrendingTopSignalOut


class TrendingTopicOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    theme: str = Field(validation_alias="topic")
    languages: list[str] = []  # languages its signals were found under, most signals first
    score: float
    trending: bool
    source_count: int  # sources that corroborate the topic
    sources: list[TrendingSourceOut]


class TrendingCategoryOut(BaseModel):
    theme: str
    signal_count: int  # distinct signals carrying it in the window (and language, if filtered)


class TrendingStackDemandOut(BaseModel):
    language: str
    demand_score: Optional[float] = None  # 0-1, null when no job source is usable for it


class TrendingNoThemesOut(BaseModel):
    source: str
    reason: str  # why its signals can't be ranked by theme
    signal_count: int  # its signals in the window, left out of the ranking


class TrendingSkippedSourceOut(BaseModel):
    source: str
    reason: str
    signal_count: int
    min_sample: int


class TrendingAwaitingOut(BaseModel):
    source: str
    signals: int  # signals without two snapshots yet, so no growth speed


class RisingSignalOut(BaseModel):
    source: str
    topic: str
    title: str
    url: str
    tags: list[str]
    metric: int  # latest total (e.g. stars)
    metric_label: str
    velocity_per_day: float
    days_observed: int
    change: int  # total gained (or lost) between the first and the last snapshot
    first_seen: date
    last_seen: date


class RisingOut(BaseModel):
    window_days: int
    generated_at: datetime
    awaiting_history: int  # signals still without a measurable speed
    data: list[RisingSignalOut]


class TrendingOut(BaseModel):
    window_days: int
    language: Optional[str] = None  # the language filter, when one was given
    category: Optional[str] = None  # the category filter, when one was given
    # Themes too broad to rank (SIGNALS_THEME_CATEGORIES): offered as filters instead.
    categories: list[TrendingCategoryOut] = []
    generated_at: datetime
    # The stack's job-market demand when `language` is set. Context only: it is not in any score.
    stack_demand: Optional[TrendingStackDemandOut] = None
    sources_without_themes: list[TrendingNoThemesOut] = []
    sources_scored: list[str]
    sources_skipped: list[TrendingSkippedSourceOut]
    awaiting_history: list[TrendingAwaitingOut]
    data: list[TrendingTopicOut]
