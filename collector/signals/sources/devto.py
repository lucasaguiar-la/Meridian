import requests

from collector.signals.base import USER_AGENT, Signal, SignalSource, SignalType, from_iso
from collector.signals.themes import extract_themes
from config.settings import settings

API_URL = "https://dev.to/api/articles"

# dev.to has no keyword search, only tag filtering, and its tags are plain words.
TAG_OVERRIDES = {
    "c++": "cpp",
    "c#": "csharp",
}


class DevToSource(SignalSource):
    """Trend: the most reacted-to dev.to articles tagged with a language (API v1)."""

    name = "devto"
    signal_type = SignalType.TREND

    def __init__(self, window_days: int | None = None) -> None:
        self._window_days = settings.devto_window_days if window_days is None else window_days
        self._session = requests.Session()
        self._session.headers.update(
            {
                "Accept": "application/vnd.forem.api-v1+json",
                "User-Agent": USER_AGENT,
            }
        )

    def fetch_topic(self, topic: str, limit: int) -> list[Signal]:
        response = self._session.get(
            API_URL,
            params={
                "tag": TAG_OVERRIDES.get(topic, topic),
                # Articles from the last N days, ordered by reactions.
                "top": self._window_days,
                "per_page": min(limit, 1000),
            },
            timeout=30,
        )
        response.raise_for_status()

        signals = []
        for article in response.json()[:limit]:
            tags = article.get("tag_list") or article.get("tags") or []
            if isinstance(tags, str):  # some payloads send "python, beginners"
                tags = [t.strip() for t in tags.split(",") if t.strip()]
            signals.append(
                Signal(
                    source=self.name,
                    type=self.signal_type,
                    title=article["title"],
                    url=article["url"],
                    tags=tuple(dict.fromkeys([topic, *tags])),
                    themes=extract_themes(tags),
                    metric=int(article.get("public_reactions_count") or 0),
                    metric_label="reactions",
                    topic=topic,
                    published_at=from_iso(article["published_timestamp"]),
                )
            )
        return signals
