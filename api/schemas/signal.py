from datetime import datetime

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
