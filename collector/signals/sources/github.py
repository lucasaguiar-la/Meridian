from typing import Optional

from collector.github_client import GitHubClient
from collector.signals.base import Signal, SignalSource, SignalType, from_iso
from config.settings import settings


class GitHubSource(SignalSource):
    """Trend: rising repositories of a language.

    The search keeps only repositories created within `created_within_days`
    and pushed within `pushed_within_days` (0 turns a filter off), so the
    most-starred ones among the new and active come up instead of the
    all-time famous ones.
    """

    name = "github"
    signal_type = SignalType.TREND

    def __init__(
        self,
        client: Optional[GitHubClient] = None,
        created_within_days: Optional[int] = None,
        pushed_within_days: Optional[int] = None,
    ) -> None:
        self._client = client
        self._created_within_days = (
            settings.signals_github_created_within_days
            if created_within_days is None
            else created_within_days
        )
        self._pushed_within_days = (
            settings.signals_github_pushed_within_days
            if pushed_within_days is None
            else pushed_within_days
        )

    def fetch_topic(self, topic: str, limit: int) -> list[Signal]:
        if self._client is None:
            self._client = GitHubClient()
        result = self._client.search_repositories(
            language=topic,
            per_page=limit,
            created_within_days=self._created_within_days,
            pushed_within_days=self._pushed_within_days,
        )

        signals = []
        for repo in result.get("items", [])[:limit]:
            description = (repo.get("description") or "").strip()
            title = repo["full_name"]
            if description:
                title = f"{title} — {description[:120]}"
            tags = [topic, *(repo.get("topics") or [])]
            signals.append(
                Signal(
                    source=self.name,
                    type=self.signal_type,
                    title=title,
                    url=repo["html_url"],
                    tags=tuple(dict.fromkeys(tags)),
                    metric=int(repo.get("stargazers_count", 0)),
                    metric_label="stars",
                    topic=topic,
                    published_at=from_iso(repo["pushed_at"]),
                )
            )
        return signals
