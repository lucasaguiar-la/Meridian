"""Common contract for signal sources.

Every source adapter turns whatever its upstream API returns into `Signal`
objects, so the rest of the system (pipeline, DB, API) never needs to know
where a signal came from.
"""
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import ClassVar, Optional, Sequence

logger = logging.getLogger("meridian.signals")

# Sent to APIs that ask clients to identify themselves.
USER_AGENT = "Meridian (https://github.com/lucasaguiar-la/Meridian)"


class SourceError(Exception):
    """A source failed for every topic it was asked about."""


class SignalType(str, Enum):
    TREND = "trend"
    PAIN = "pain"
    QUESTION = "question"


@dataclass(frozen=True)
class Signal:
    source: str
    type: SignalType
    title: str
    url: str
    tags: tuple[str, ...]
    metric: int  # raw upstream number (stars, score, upvotes...)
    published_at: datetime  # timezone-aware, UTC
    metric_label: str = ""  # unit of `metric`, e.g. "stars", "score", "upvotes"
    # The language axis: the language that was searched, used for history/growth.
    topic: str = ""
    # The theme axis: what the item says it is about (repository topics, article or
    # question tags), without language names. Empty for sources without such tags.
    themes: tuple[str, ...] = ()
    # Extra engagement numbers, only for sources that have them (GitHub issues).
    reactions_total: Optional[int] = None  # every reaction, of any kind
    comments_count: Optional[int] = None

    def __post_init__(self) -> None:
        if self.published_at.tzinfo is None:
            raise ValueError("Signal.published_at must be timezone-aware")


def from_timestamp(ts: float) -> datetime:
    return datetime.fromtimestamp(ts, tz=timezone.utc)


def from_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


class SignalSource(ABC):
    """A source of signals. Subclasses implement `fetch_topic`."""

    name: ClassVar[str]
    signal_type: ClassVar[SignalType]
    # True when `metric` only ever accumulates (GitHub stars). Then its growth
    # speed (per day, from our snapshots) says more than the raw total does.
    cumulative_metric: ClassVar[bool] = False
    # False keeps the source out of the per-topic analytics (/signals/trending and
    # /signals/growth): its signals are only listed.
    in_topic_analytics: ClassVar[bool] = True
    # Why its signals carry no themes (they can't take part in the theme ranking), or
    # "" when they do (see collector/signals/themes.py).
    no_themes_reason: ClassVar[str] = ""

    def is_configured(self) -> bool:
        """False when the source can't run (e.g. missing credentials)."""
        return True

    @abstractmethod
    def fetch_topic(self, topic: str, limit: int) -> list[Signal]:
        """Return up to `limit` signals for a single topic (e.g. a language)."""

    def fetch(self, topics: Sequence[str], limit_per_topic: int) -> list[Signal]:
        """Fetch every topic, isolating failures per topic.

        Raises SourceError only when every topic failed. The topics that failed
        are kept in `last_failures` ("topic: error"), so a run that lost some of
        them can be reported as partial instead of a plain success.
        """
        signals: list[Signal] = []
        failures: list[str] = []
        self.last_failures = failures
        for topic in topics:
            try:
                signals.extend(self.fetch_topic(topic, limit_per_topic))
            except Exception as exc:
                logger.warning("Signal source %s failed for topic %s: %s", self.name, topic, exc)
                failures.append(f"{topic}: {exc}")
        if topics and len(failures) == len(topics):
            raise SourceError(f"{self.name} failed for all topics ({failures[0]})")
        return signals
