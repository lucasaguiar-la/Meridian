import re
import time

import requests

from collector.market_client import LANGUAGE_KEYWORD_OVERRIDES
from collector.signals.base import (
    USER_AGENT,
    Signal,
    SignalSource,
    SignalType,
    from_timestamp,
)
from config.settings import settings

API_URL = "https://hn.algolia.com/api/v1/search"
ITEM_URL = "https://news.ycombinator.com/item?id={}"


def title_matches(title: str, topic: str) -> bool:
    """Whole-word match of the language in a story title.

    Algolia drops punctuation, so a query for "c++" or "c#" is really a query
    for "c", and "go" matches the common verb. Checking the title ourselves
    keeps those out: `+` and `#` count as part of the word, and "go" only
    counts as "golang" or the capitalised "Go" ("Go 1.23 released").
    """
    if topic == "go":
        return bool(re.search(r"(?<![\w+#])(golang|Go)(?![\w+#])", title))
    keyword = LANGUAGE_KEYWORD_OVERRIDES.get(topic, topic)
    pattern = rf"(?<![\w+#]){re.escape(keyword)}(?![\w+#])"
    return bool(re.search(pattern, title, flags=re.IGNORECASE))


class HackerNewsSource(SignalSource):
    """Trend: the most discussed Hacker News stories about a language (Algolia search API)."""

    name = "hackernews"
    signal_type = SignalType.TREND
    no_themes_reason = "Hacker News stories have no tags"

    def __init__(self, window_days: int | None = None) -> None:
        self._window_days = (
            settings.hackernews_window_days if window_days is None else window_days
        )
        self._session = requests.Session()
        self._session.headers.update(
            {"Accept": "application/json", "User-Agent": USER_AGENT}
        )

    def fetch_topic(self, topic: str, limit: int) -> list[Signal]:
        keyword = LANGUAGE_KEYWORD_OVERRIDES.get(topic, topic)
        since = int(time.time()) - self._window_days * 86400
        response = self._session.get(
            API_URL,
            params={
                "query": keyword,
                "tags": "story",
                "restrictSearchableAttributes": "title",
                "numericFilters": f"created_at_i>{since}",
                # Fetch extra: the title filter below drops false matches.
                "hitsPerPage": min(limit * 2, 100),
            },
            timeout=30,
        )
        response.raise_for_status()

        signals: list[Signal] = []
        for hit in response.json().get("hits", []):
            title = (hit.get("title") or "").strip()
            if not title or not title_matches(title, topic):
                continue
            signals.append(
                Signal(
                    source=self.name,
                    type=self.signal_type,
                    title=title,
                    # Always the discussion page: `url` is empty for Ask HN.
                    url=ITEM_URL.format(hit["objectID"]),
                    tags=(topic,),
                    metric=int(hit.get("points") or 0),
                    metric_label="points",
                    topic=topic,
                    published_at=from_timestamp(hit["created_at_i"]),
                )
            )
            if len(signals) >= limit:
                break
        return signals
