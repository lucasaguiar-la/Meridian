import time
from typing import Optional

import requests

from collector.market_client import LANGUAGE_KEYWORD_OVERRIDES
from collector.signals.base import Signal, SignalSource, SignalType, from_timestamp
from config.settings import settings

TOKEN_URL = "https://www.reddit.com/api/v1/access_token"
API_BASE = "https://oauth.reddit.com"
WEB_BASE = "https://www.reddit.com"

# Keyword heuristic: posts about a language that also complain about something.
PAIN_TERMS = ["frustrating", "annoying", "struggling", '"pain point"', "hate"]


class RedditSource(SignalSource):
    """Pain: top posts of the week complaining about a language."""

    name = "reddit"
    signal_type = SignalType.PAIN
    no_themes_reason = "a subreddit is not a theme, and posts have no tags"

    def __init__(
        self,
        client_id: Optional[str] = None,
        client_secret: Optional[str] = None,
        user_agent: Optional[str] = None,
        subreddits: Optional[list[str]] = None,
    ) -> None:
        self._client_id = settings.reddit_client_id if client_id is None else client_id
        self._client_secret = (
            settings.reddit_client_secret if client_secret is None else client_secret
        )
        if subreddits is None:
            subreddits = [s.strip() for s in settings.reddit_subreddits.split(",") if s.strip()]
        self._subreddits = subreddits
        self._session = requests.Session()
        self._session.headers.update(
            {"User-Agent": settings.reddit_user_agent if user_agent is None else user_agent}
        )
        self._token: Optional[str] = None
        self._token_expires_at = 0.0

    def is_configured(self) -> bool:
        return bool(self._client_id and self._client_secret and self._subreddits)

    def _get_token(self) -> str:
        if self._token and time.time() < self._token_expires_at - 30:
            return self._token
        response = self._session.post(
            TOKEN_URL,
            auth=(self._client_id, self._client_secret),
            data={"grant_type": "client_credentials"},
            timeout=30,
        )
        response.raise_for_status()
        payload = response.json()
        self._token = payload["access_token"]
        self._token_expires_at = time.time() + int(payload.get("expires_in", 3600))
        return self._token

    def fetch_topic(self, topic: str, limit: int) -> list[Signal]:
        keyword = LANGUAGE_KEYWORD_OVERRIDES.get(topic, topic)
        query = f'"{keyword}" ({" OR ".join(PAIN_TERMS)})'

        response = self._session.get(
            f"{API_BASE}/r/{'+'.join(self._subreddits)}/search",
            headers={"Authorization": f"Bearer {self._get_token()}"},
            params={
                "q": query,
                "restrict_sr": 1,
                "sort": "top",
                "t": "week",
                "limit": limit,
            },
            timeout=30,
        )
        response.raise_for_status()
        children = response.json().get("data", {}).get("children", [])

        signals = []
        for child in children[:limit]:
            post = child["data"]
            signals.append(
                Signal(
                    source=self.name,
                    type=self.signal_type,
                    title=post["title"],
                    url=f"{WEB_BASE}{post['permalink']}",
                    tags=tuple(dict.fromkeys([topic, post["subreddit"]])),
                    metric=int(post.get("score", 0)),
                    metric_label="upvotes",
                    topic=topic,
                    published_at=from_timestamp(post["created_utc"]),
                )
            )
        return signals
