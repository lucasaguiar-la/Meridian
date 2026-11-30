import time
import logging
from typing import Optional
from datetime import date, datetime, timedelta, timezone

import requests

from config.settings import settings

logger = logging.getLogger("meridian.collector")

GITHUB_API_BASE = "https://api.github.com"


class RateLimitError(Exception):
    pass


def build_search_query(
    language: str,
    *,
    created_within_days: Optional[int] = None,
    pushed_within_days: Optional[int] = None,
    min_stars: Optional[int] = None,
    max_stars: Optional[int] = None,
    today: Optional[date] = None,
) -> str:
    """GitHub search query for a language, optionally limited by repo age and stars.

    `created:>` keeps repositories created in the last N days and `pushed:>`
    those with a push in the last N days (both dates in UTC). A missing or
    non-positive N leaves that filter out.

    The star range says what counts as "famous": `min_stars=50, max_stars=1000`
    gives `stars:50..1000`, so anything above the maximum is left out. A missing
    or non-positive `max_stars` means no upper bound (`stars:>=min`). With no
    arguments at all this is the plain "popular" query the main collector has
    always used (`stars:>50`).
    """
    today = today or datetime.now(timezone.utc).date()
    if min_stars is None and max_stars is None:
        stars = "stars:>50"
    else:
        low = max(min_stars or 0, 0)
        stars = f"stars:{low}..{max_stars}" if max_stars and max_stars > 0 else f"stars:>={low}"
    query = f"language:{language} {stars}"
    if created_within_days and created_within_days > 0:
        query += f" created:>{today - timedelta(days=created_within_days):%Y-%m-%d}"
    if pushed_within_days and pushed_within_days > 0:
        query += f" pushed:>{today - timedelta(days=pushed_within_days):%Y-%m-%d}"
    return query


class GitHubClient:
    def __init__(self, token: Optional[str] = None):
        self._token = token or settings.github_token
        self._session = requests.Session()
        self._session.headers.update({
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        })
        if self._token:
            self._session.headers["Authorization"] = f"Bearer {self._token}"

    def _get(self, path: str, params: Optional[dict] = None) -> dict | list:
        url = f"{GITHUB_API_BASE}{path}"
        response = self._session.get(url, params=params, timeout=30)
        self._check_rate_limit(response)
        response.raise_for_status()
        return response.json()

    def _check_rate_limit(self, response: requests.Response) -> None:
        remaining = int(response.headers.get("X-RateLimit-Remaining", 1))
        reset_ts = int(response.headers.get("X-RateLimit-Reset", 0))

        if response.status_code == 403 and remaining == 0:
            wait_seconds = max(reset_ts - int(time.time()), 0) + 5
            logger.warning(
                "GitHub rate limit reached. Waiting %d seconds.", wait_seconds,
                extra={"reset_at": datetime.fromtimestamp(reset_ts, tz=timezone.utc).isoformat()},
            )
            time.sleep(wait_seconds)
            raise RateLimitError("Rate limit hit; caller should retry.")

        if remaining < 50:
            logger.info("GitHub rate limit low: %d requests remaining.", remaining)

    def search_repositories(
        self,
        language: str,
        per_page: int = 100,
        page: int = 1,
        *,
        created_within_days: Optional[int] = None,
        pushed_within_days: Optional[int] = None,
        min_stars: Optional[int] = None,
        max_stars: Optional[int] = None,
    ) -> dict:
        params = {
            "q": build_search_query(
                language,
                created_within_days=created_within_days,
                pushed_within_days=pushed_within_days,
                min_stars=min_stars,
                max_stars=max_stars,
            ),
            "sort": "stars",
            "order": "desc",
            "per_page": min(per_page, 100),
            "page": page,
        }
        return self._get("/search/repositories", params=params)

    def get_repository(self, owner: str, repo: str) -> dict:
        return self._get(f"/repos/{owner}/{repo}")

    def get_rate_limit_status(self) -> dict:
        return self._get("/rate_limit")
