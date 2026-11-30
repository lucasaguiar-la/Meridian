from typing import Optional, Sequence

from collector.github_client import GitHubClient, build_search_query, parse_repo_topics
from collector.signals.base import Signal, SignalSource, SignalType, from_iso, logger
from config.settings import settings


class GitHubSource(SignalSource):
    """Trend: rising repositories of a language.

    The search keeps only repositories created within `created_within_days`
    and pushed within `pushed_within_days` (0 turns a filter off) and with
    between `min_stars` and `max_stars` stars (max 0 = no upper bound). The star
    range defines "famous": above `max_stars` a repository is left out, so the
    most-starred ones among the new, active and still unknown come up. Forks and
    archived repositories are left out, and `repo_topics` (GitHub `topic:`
    qualifiers, all required) narrows the search further when set.
    """

    name = "github"
    signal_type = SignalType.TREND

    def __init__(
        self,
        client: Optional[GitHubClient] = None,
        created_within_days: Optional[int] = None,
        pushed_within_days: Optional[int] = None,
        min_stars: Optional[int] = None,
        max_stars: Optional[int] = None,
        exclude_forks: Optional[bool] = None,
        exclude_archived: Optional[bool] = None,
        repo_topics: Optional[Sequence[str]] = None,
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
        self._min_stars = settings.signals_github_min_stars if min_stars is None else min_stars
        self._max_stars = settings.signals_github_max_stars if max_stars is None else max_stars
        self._exclude_forks = (
            settings.signals_github_exclude_forks if exclude_forks is None else exclude_forks
        )
        self._exclude_archived = (
            settings.signals_github_exclude_archived
            if exclude_archived is None
            else exclude_archived
        )
        self._repo_topics = parse_repo_topics(
            settings.signals_github_topics if repo_topics is None else repo_topics
        )

    def fetch_topic(self, topic: str, limit: int) -> list[Signal]:
        if self._client is None:
            self._client = GitHubClient()
        result = self._client.search_repositories(
            language=topic, per_page=limit, **self._search_args()
        )

        if not result.get("items"):
            self._warn_empty(topic)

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

    def _search_args(self) -> dict:
        return dict(
            created_within_days=self._created_within_days,
            pushed_within_days=self._pushed_within_days,
            min_stars=self._min_stars,
            max_stars=self._max_stars,
            exclude_forks=self._exclude_forks,
            exclude_archived=self._exclude_archived,
            repo_topics=self._repo_topics,
        )

    def _warn_empty(self, topic: str) -> None:
        """Say why a search came back empty: the filters are strict and stack up."""
        query = build_search_query(topic, **self._search_args())
        if self._repo_topics:
            hint = (
                "SIGNALS_GITHUB_TOPICS is ANDed (the repository must have ALL of "
                f"{', '.join(self._repo_topics)}) and many repositories have no topics "
                "at all; try fewer topics, or none"
            )
        else:
            hint = "try a wider star range or longer created/pushed windows"
        logger.warning(
            "GitHub search for %s returned no repositories (query: %s); %s", topic, query, hint
        )
