import html
import time
from typing import Optional

import requests

from collector.signals.base import Signal, SignalSource, SignalType, from_timestamp
from config.settings import settings

API_URL = "https://api.stackexchange.com/2.3/questions"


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
        items = response.json().get("items", [])

        return [
            Signal(
                source=self.name,
                type=self.signal_type,
                title=html.unescape(item["title"]),
                url=item["link"],
                tags=tuple(item.get("tags") or [topic]),
                metric=int(item.get("score", 0)),
                metric_label="score",
                topic=topic,
                published_at=from_timestamp(item["creation_date"]),
            )
            for item in items[:limit]
        ]
