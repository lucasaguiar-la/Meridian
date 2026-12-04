from collections import Counter
from typing import Optional, Sequence
from urllib.parse import urlsplit

from collector.github_client import GitHubClient, build_issue_search_query, parse_labels
from collector.signals.base import Signal, SignalSource, SignalType, from_iso, logger
from config.settings import settings

PAGE_SIZE = 100  # one search call per language; GitHub caps a page at 100


def repository_of(issue_url: str) -> str:
    """"owner/repo" from an issue URL such as https://github.com/owner/repo/issues/1."""
    return "/".join(urlsplit(issue_url).path.strip("/").split("/")[:2])


def _thumbs_up(issue: dict) -> int:
    return int((issue.get("reactions") or {}).get("+1") or 0)


def _reactions_total(issue: dict) -> int:
    return int((issue.get("reactions") or {}).get("total_count") or 0)


def _comments(issue: dict) -> int:
    return int(issue.get("comments") or 0)


def _engagement(issue: dict) -> int:
    return _reactions_total(issue) + _comments(issue)


class GitHubIssuesSource(SignalSource):
    """Pain: open feature requests that many people reacted to.

    Searches the open issues of repositories written in a language that carry one
    of `labels`, have at least `min_reactions` reactions and were opened within
    `created_within_days`. A single search sorted by thumbs up feeds two
    rankings, by thumbs up and by reactions plus comments (the second is computed
    over that page, to spend one call per language on the search rate limit). The
    selection alternates between them, so both orders are well represented, and
    keeps at most `max_per_repo` issues of one repository.
    """

    name = "github_issues"
    signal_type = SignalType.PAIN
    in_topic_analytics = False

    def __init__(
        self,
        client: Optional[GitHubClient] = None,
        labels: Optional[Sequence[str]] = None,
        min_reactions: Optional[int] = None,
        created_within_days: Optional[int] = None,
        max_per_repo: Optional[int] = None,
    ) -> None:
        self._client = client
        self._labels = parse_labels(
            settings.signals_github_issues_labels if labels is None else labels
        )
        self._min_reactions = (
            settings.signals_github_issues_min_reactions
            if min_reactions is None
            else min_reactions
        )
        self._created_within_days = (
            settings.signals_github_issues_created_within_days
            if created_within_days is None
            else created_within_days
        )
        self._max_per_repo = (
            settings.signals_github_issues_max_per_repo if max_per_repo is None else max_per_repo
        )

    def is_configured(self) -> bool:
        # Without labels the search would return any issue, not feature requests.
        return bool(self._labels)

    def fetch_topic(self, topic: str, limit: int) -> list[Signal]:
        if self._client is None:
            self._client = GitHubClient()
        search = dict(
            labels=self._labels,
            min_reactions=self._min_reactions,
            created_within_days=self._created_within_days,
        )
        result = self._client.search_issues(topic, per_page=PAGE_SIZE, **search)
        if result.get("incomplete_results"):
            logger.warning("GitHub issue search for %s timed out; results are incomplete", topic)
        items = result.get("items", [])
        if not items:
            logger.warning(
                "GitHub issue search for %s returned nothing (query: %s); try other labels, "
                "a lower reaction floor or a longer window",
                topic, build_issue_search_query(topic, **search),
            )
            return []

        # The query already asks for open issues; bots and pull requests are dropped too.
        wanted = [
            issue for issue in items
            if issue.get("state", "open") == "open"
            and "pull_request" not in issue
            and (issue.get("user") or {}).get("type") != "Bot"
        ]
        return [self._to_signal(issue, topic) for issue in self._select(wanted, limit)]

    def _select(self, issues: list[dict], limit: int) -> list[dict]:
        rankings = [
            iter(sorted(issues, key=lambda i: (_thumbs_up(i), _engagement(i)), reverse=True)),
            iter(sorted(issues, key=lambda i: (_engagement(i), _thumbs_up(i)), reverse=True)),
        ]
        selected: dict[str, dict] = {}
        per_repo: Counter = Counter()
        turn = 0
        while rankings and len(selected) < limit:
            ranking = rankings[turn % len(rankings)]
            for issue in ranking:
                url = issue["html_url"]
                repo = repository_of(url).lower()
                if url in selected:
                    continue
                if self._max_per_repo > 0 and per_repo[repo] >= self._max_per_repo:
                    continue
                selected[url] = issue
                per_repo[repo] += 1
                turn += 1
                break
            else:
                rankings.remove(ranking)
        return list(selected.values())

    def _to_signal(self, issue: dict, topic: str) -> Signal:
        labels = [label["name"] for label in issue.get("labels") or []]
        return Signal(
            source=self.name,
            type=self.signal_type,
            title=issue["title"],
            url=issue["html_url"],
            tags=tuple(dict.fromkeys([topic, *labels])),
            metric=_thumbs_up(issue),
            metric_label="thumbs_up",
            reactions_total=_reactions_total(issue),
            comments_count=_comments(issue),
            topic=topic,
            # Creation, not last update: comments move `updated_at` all the time.
            published_at=from_iso(issue["created_at"]),
        )
