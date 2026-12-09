import time
from collections import Counter
from typing import Callable, Optional, Sequence

from collector.github_client import GitHubClient, build_search_query, parse_repo_topics
from collector.signals.base import Signal, SignalSource, SignalType, from_iso, logger
from collector.signals.junk import junk_reason
from collector.signals.themes import extract_themes
from config.settings import settings

OVERFETCH = 5  # candidates fetched per wanted signal: filters drop some (GitHub caps a page at 100)
README_CACHE_SECONDS = 7 * 86400

# full_name -> (checked_at, readme size). Module level so it outlives the
# per-cycle source instances: a README rarely changes and each check is a call.
_readme_cache: dict[str, tuple[float, int]] = {}


def _load_famous(language: str, top_n: int) -> set[str]:
    """The stored top repositories of `language`; empty (with a warning) if the DB fails."""
    from db.famous_repos import famous_full_names
    from db.session import SessionLocal

    db = None
    try:
        db = SessionLocal()
        return famous_full_names(db, language, top_n)
    except Exception as exc:
        logger.warning("Could not load the famous-repositories blocklist for %s: %s", language, exc)
        return set()
    finally:
        if db is not None:
            db.close()


class GitHubSource(SignalSource):
    """Trend: rising repositories of a language.

    The search keeps only repositories created within `created_within_days`
    and pushed within `pushed_within_days` (0 turns a filter off) and with
    between `min_stars` and `max_stars` stars (max 0 = no upper bound). The star
    range defines "famous": above `max_stars` a repository is left out, so the
    most-starred ones among the new, active and still unknown come up. Forks and
    archived repositories are left out, and `repo_topics` (GitHub `topic:`
    qualifiers, all required) narrows the search further when set. `help_wanted` keeps only
    repositories with open `help wanted` and/or `good first issue` issues.

    The results are then cleaned: junk (awesome-lists, courses and tutorials,
    dotfiles, mirrors, templates) is dropped, a license and a minimal README
    are required, and the repositories already on the stored top-N of the
    language (the collector's "front page") are blocklisted.
    """

    name = "github"
    signal_type = SignalType.TREND
    cumulative_metric = True  # stars: what matters for "rising" is stars gained per day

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
        help_wanted: Optional[str] = None,
        exclude_junk: Optional[bool] = None,
        junk_words: Optional[Sequence[str]] = None,
        require_license: Optional[bool] = None,
        min_readme_bytes: Optional[int] = None,
        blocklist_top_n: Optional[int] = None,
        blocklist_loader: Optional[Callable[[str, int], set[str]]] = None,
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
        self._help_wanted = (
            settings.signals_github_help_wanted if help_wanted is None else help_wanted
        )
        self._exclude_junk = (
            settings.signals_github_exclude_junk if exclude_junk is None else exclude_junk
        )
        self._junk_words = parse_repo_topics(
            settings.signals_github_junk_words if junk_words is None else junk_words
        )
        self._require_license = (
            settings.signals_github_require_license
            if require_license is None
            else require_license
        )
        self._min_readme_bytes = (
            settings.signals_github_min_readme_bytes
            if min_readme_bytes is None
            else min_readme_bytes
        )
        self._blocklist_top_n = (
            settings.signals_github_blocklist_top_n
            if blocklist_top_n is None
            else blocklist_top_n
        )
        self._blocklist_loader = blocklist_loader or _load_famous
        self._blocklists: dict[str, set[str]] = {}
        self._readme_checks_broken = False

    # -- fetching -------------------------------------------------------------

    def fetch_topic(self, topic: str, limit: int) -> list[Signal]:
        if self._client is None:
            self._client = GitHubClient()
        result = self._client.search_repositories(
            language=topic, per_page=min(limit * OVERFETCH, 100), **self._search_args()
        )
        candidates = result.get("items", [])
        if not candidates:
            self._warn_empty(topic)
            return []

        blocklist = self._blocklist(topic)
        rejected: Counter = Counter()
        signals: list[Signal] = []
        for repo in candidates:
            if len(signals) >= limit:
                break
            reason = self._reject_reason(repo, blocklist) or self._readme_reason(repo)
            if reason:
                rejected[reason] += 1
                continue
            signals.append(self._to_signal(repo, topic))

        if rejected:
            logger.info(
                "GitHub source for %s: kept %d of %d candidates, dropped %s",
                topic, len(signals), len(candidates), dict(rejected),
            )
        if not signals:
            logger.warning(
                "GitHub search for %s found %d repositories but every one was filtered out "
                "(%s); loosen the junk/license/README/blocklist settings or the search filters",
                topic, len(candidates), dict(rejected),
            )
        return signals

    def _to_signal(self, repo: dict, topic: str) -> Signal:
        description = (repo.get("description") or "").strip()
        title = repo["full_name"]
        if description:
            title = f"{title} — {description[:120]}"
        repo_topics = repo.get("topics") or []
        tags = [topic, *repo_topics]
        return Signal(
            source=self.name,
            type=self.signal_type,
            title=title,
            url=repo["html_url"],
            tags=tuple(dict.fromkeys(tags)),
            themes=extract_themes(repo_topics),
            metric=int(repo.get("stargazers_count", 0)),
            metric_label="stars",
            topic=topic,
            published_at=from_iso(repo["pushed_at"]),
        )

    # -- filters --------------------------------------------------------------

    def _blocklist(self, topic: str) -> set[str]:
        if self._blocklist_top_n <= 0:
            return set()
        if topic not in self._blocklists:
            self._blocklists[topic] = self._blocklist_loader(topic, self._blocklist_top_n)
        return self._blocklists[topic]

    def _reject_reason(self, repo: dict, blocklist: set[str]) -> Optional[str]:
        """Cheap checks on the search item itself (no extra API call)."""
        if (repo.get("full_name") or "").lower() in blocklist:
            return "famous (top of the collector)"
        if self._exclude_junk:
            reason = junk_reason(repo, self._junk_words)
            if reason:
                return reason
        if self._require_license and not repo.get("license"):
            return "no license"
        return None

    def _readme_reason(self, repo: dict) -> Optional[str]:
        """Needs one API call per repository, so it runs last and results are cached."""
        if self._min_readme_bytes <= 0 or self._readme_checks_broken:
            return None
        full_name = repo["full_name"]
        cached = _readme_cache.get(full_name)
        if cached and time.time() - cached[0] < README_CACHE_SECONDS:
            size = cached[1]
        else:
            try:
                size = self._client.get_readme_size(full_name)
            except Exception as exc:
                # Don't hammer a failing endpoint, and don't lose signals over it.
                self._readme_checks_broken = True
                logger.warning(
                    "README check failed (%s); keeping repositories without verifying "
                    "their README until the next cycle", exc,
                )
                return None
            _readme_cache[full_name] = (time.time(), size)
        return None if size >= self._min_readme_bytes else "README too short or missing"

    # -- diagnostics ----------------------------------------------------------

    def _search_args(self) -> dict:
        return dict(
            created_within_days=self._created_within_days,
            pushed_within_days=self._pushed_within_days,
            min_stars=self._min_stars,
            max_stars=self._max_stars,
            exclude_forks=self._exclude_forks,
            exclude_archived=self._exclude_archived,
            repo_topics=self._repo_topics,
            exclude_junk=self._exclude_junk,
            help_wanted=self._help_wanted,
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
        if self._help_wanted != "off":
            hint += (
                "; SIGNALS_GITHUB_HELP_WANTED only counts issues labelled exactly "
                "`help wanted` / `good first issue`"
            )
        logger.warning(
            "GitHub search for %s returned no repositories (query: %s); %s", topic, query, hint
        )
