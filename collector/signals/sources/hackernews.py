import re
import time
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

import requests

from collector.market_client import LANGUAGE_KEYWORD_OVERRIDES
from collector.signals.base import (
    USER_AGENT,
    Signal,
    SignalSource,
    SignalType,
    from_timestamp,
    logger,
)
from collector.signals.theme_matching import ThemeMatcher
from collector.signals.themes import parse_theme_list
from config.settings import settings

API_URL = "https://hn.algolia.com/api/v1/search"
ITEM_URL = "https://news.ycombinator.com/item?id={}"

# The vocabulary a title is matched against: the themes of recently collected signals.
VOCABULARY_DAYS = 30


def _load_vocabulary(min_signals: int) -> set[str]:
    """Themes of the other sources, from the database; empty (with a warning) if it fails."""
    from db.session import SessionLocal
    from db.signal_queries import theme_vocabulary

    db = None
    try:
        db = SessionLocal()
        return theme_vocabulary(
            db,
            exclude_source=HackerNewsSource.name,
            since=datetime.now(timezone.utc) - timedelta(days=VOCABULARY_DAYS),
            min_signals=min_signals,
        )
    except Exception as exc:
        logger.warning("Could not load the theme vocabulary for Hacker News titles: %s", exc)
        return set()
    finally:
        if db is not None:
            db.close()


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
    """Trend: the most discussed Hacker News stories about a language (Algolia search API).

    Stories have no tags, so their themes are the known themes (those of the other
    sources) found as whole words in the title; see `theme_matching.py`.
    """

    name = "hackernews"
    signal_type = SignalType.TREND

    def __init__(
        self,
        window_days: int | None = None,
        vocabulary_loader: Optional[Callable[[int], set[str]]] = None,
        vocabulary_min_signals: Optional[int] = None,
        ambiguous_terms: Optional[str] = None,
    ) -> None:
        self._window_days = (
            settings.hackernews_window_days if window_days is None else window_days
        )
        self._vocabulary_loader = vocabulary_loader or _load_vocabulary
        self._vocabulary_min_signals = (
            settings.signals_hackernews_vocab_min_signals
            if vocabulary_min_signals is None
            else vocabulary_min_signals
        )
        self._ambiguous_terms = parse_theme_list(
            settings.signals_theme_ambiguous_terms if ambiguous_terms is None else ambiguous_terms
        )
        self._matcher: Optional[ThemeMatcher] = None
        self._session = requests.Session()
        self._session.headers.update(
            {"Accept": "application/json", "User-Agent": USER_AGENT}
        )

    def _theme_matcher(self) -> ThemeMatcher:
        # Built once per instance (one collection cycle): the vocabulary is a query.
        if self._matcher is None:
            vocabulary = self._vocabulary_loader(self._vocabulary_min_signals)
            self._matcher = ThemeMatcher(vocabulary, ignore=self._ambiguous_terms)
        return self._matcher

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
                    themes=self._theme_matcher().match(title),
                    metric=int(hit.get("points") or 0),
                    metric_label="points",
                    topic=topic,
                    published_at=from_timestamp(hit["created_at_i"]),
                )
            )
            if len(signals) >= limit:
                break
        return signals
