from typing import Optional

from collector.github_client import GitHubClient
from collector.signals.base import Signal, SignalSource, SignalType, from_iso


class GitHubSource(SignalSource):
    """Trend: the most-starred repositories of a language."""

    name = "github"
    signal_type = SignalType.TREND

    def __init__(self, client: Optional[GitHubClient] = None) -> None:
        self._client = client

    def fetch_topic(self, topic: str, limit: int) -> list[Signal]:
        if self._client is None:
            self._client = GitHubClient()
        result = self._client.search_repositories(language=topic, per_page=limit)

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
