import html
import logging
import time
from typing import Optional

import requests

from collector.signals.base import Signal, SignalSource, SignalType, from_timestamp
from collector.signals.themes import extract_themes
from config.settings import settings

API_URL = "https://api.stackexchange.com/2.3/questions"

# Quota: 300 requests/day without a key, 10,000 with the free one.
LOW_QUOTA = 30

logger = logging.getLogger("meridian.signals")


class StackOverflowSource(SignalSource):
    """Question: the most-voted recent questions tagged with a language."""

    name = "stackoverflow"
    signal_type = SignalType.QUESTION

    def __init__(
        self, api_key: Optional[str] = None, window_days: Optional[int] = None
    ) -> None:
        self._api_key = settings.stackexchange_key if api_key is None else api_key
        self._window_days = (
            settings.stackoverflow_window_days if window_days is None else window_days
        )
        self._session = requests.Session()
        self._session.headers.update({"Accept": "application/json"})

    def fetch_topic(self, topic: str, limit: int) -> list[Signal]:
        params = {
            "site": "stackoverflow",
            "tagged": topic,
            "sort": "votes",
            "order": "desc",
            "pagesize": limit,
            "fromdate": int(time.time()) - self._window_days * 86400,
        }
        if self._api_key:
            params["key"] = self._api_key

        response = self._session.get(API_URL, params=params, timeout=30)
        response.raise_for_status()
        payload = response.json()
        # The API asks clients to pause after a throttled call; honouring it
        # avoids a temporary ban. `fetch` isolates the failure to this topic.
        if payload.get("backoff"):
            raise RuntimeError(f"Stack Exchange asked to back off {payload['backoff']}s")
        quota = payload.get("quota_remaining")
        if quota is not None and quota < LOW_QUOTA:
            logger.warning(
                "Stack Exchange quota is low (%s requests left today); set STACKEXCHANGE_KEY "
                "for 10,000/day", quota,
            )
        items = payload.get("items", [])

        return [
            Signal(
                source=self.name,
                type=self.signal_type,
                title=html.unescape(item["title"]),
                url=item["link"],
                tags=tuple(item.get("tags") or [topic]),
                themes=extract_themes(item.get("tags") or []),
                metric=int(item.get("score", 0)),
                metric_label="score",
                topic=topic,
                published_at=from_timestamp(item["creation_date"]),
            )
            for item in items[:limit]
        ]
