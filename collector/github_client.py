import re
import time
import logging
import threading
from typing import Optional, Sequence
from datetime import date, datetime, timedelta, timezone

import requests

from config.settings import settings

logger = logging.getLogger("meridian.collector")

GITHUB_API_BASE = "https://api.github.com"


class RateLimitError(Exception):
    pass


# GitHub's secondary limit (403 "You have exceeded a secondary rate limit") often
# comes without Retry-After and with quota left. GitHub asks for at least a minute;
# each new hit in a row doubles the wait, up to the cap.
SECONDARY_LIMIT_WAIT_SECONDS = 60
SECONDARY_LIMIT_MAX_WAIT_SECONDS = 300

# Searches are paced across every client of the process (the collector runs jobs
# in threads, each with its own client): one at a time, with a gap between them.
_search_pace_lock = threading.Lock()
_last_search_finished = 0.0  # time.monotonic() of the end of the last search


def is_secondary_rate_limit(response: requests.Response) -> bool:
    if response.status_code not in (403, 429):
        return False
    try:
        message = str(response.json().get("message", ""))
    except Exception:
        message = str(getattr(response, "text", ""))
    return "secondary rate limit" in message.lower()


MAX_QUERY_LENGTH = 256  # GitHub rejects longer search queries
_TOPIC_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")  # what a repository topic can be


def parse_repo_topics(value: "str | Sequence[str] | None") -> list[str]:
    """Normalise GitHub topics from a comma-separated string or a list.

    Lower-cased, de-duplicated and restricted to what GitHub allows in a
    topic (letters, digits and hyphens), so a stray space or quote can't
    change the meaning of the search query. Invalid entries are dropped.
    """
    if not value:
        return []
    items = value.split(",") if isinstance(value, str) else value
    topics = []
    for item in items:
        topic = str(item).strip().lower()
        if topic and _TOPIC_RE.match(topic) and topic not in topics:
            topics.append(topic)
    return topics


HELP_WANTED_QUALIFIERS = {
    "off": "",
    "help-wanted": " help-wanted-issues:>0",
    "good-first-issue": " good-first-issues:>0",
    "both": " help-wanted-issues:>0 good-first-issues:>0",
}
MAX_KEYWORD_LENGTH = 60
_PLAIN_LABEL_RE = re.compile(r"^[A-Za-z0-9_-]+$")  # needs no quotes in a query
_UNSAFE_LABEL_CHARS_RE = re.compile(r'["\\\x00-\x1f\x7f]')


def parse_labels(value: "str | Sequence[str] | None") -> list[str]:
    """Normalise issue labels from a comma-separated string or a list.

    Unlike repository topics, labels may contain spaces, colons or emoji. Quotes,
    backslashes and control characters are removed so a label can't break out of
    its quoted form and change the query. Duplicates are dropped ignoring case.
    """
    if not value:
        return []
    items = value.split(",") if isinstance(value, str) else value
    labels: dict[str, str] = {}
    for item in items:
        label = _UNSAFE_LABEL_CHARS_RE.sub("", str(item)).strip()
        if label:
            labels.setdefault(label.lower(), label)
    return list(labels.values())


def normalize_keyword(raw: object) -> str:
    """A keyword safe to put between quotes in a search query.

    Lower-cased, with quotes, backslashes, colons (qualifiers) and control
    characters turned into spaces and runs of whitespace collapsed. Raises
    `ValueError` for an empty or too long keyword.
    """
    cleaned = _UNSAFE_LABEL_CHARS_RE.sub(" ", str(raw or "")).replace(":", " ")
    keyword = " ".join(cleaned.lower().split())
    if not keyword:
        raise ValueError("keyword must not be empty")
    if len(keyword) > MAX_KEYWORD_LENGTH:
        raise ValueError(f"keyword must have at most {MAX_KEYWORD_LENGTH} characters")
    return keyword


def build_keyword_query(keyword: str, *, active_since: Optional[date] = None) -> str:
    """Repositories (forks left out) mentioning a keyword in name, description or topics.

    With `active_since` only the repositories that are not archived and were
    pushed after that date are counted: the ones still competing.
    """
    query = f'"{normalize_keyword(keyword)}" in:name,description,topics fork:false'
    if active_since is not None:
        query += f" archived:false pushed:>{active_since:%Y-%m-%d}"
    return query


def build_issue_search_query(
    language: str,
    *,
    labels: Sequence[str],
    min_reactions: int = 0,
    created_within_days: Optional[int] = None,
    today: Optional[date] = None,
) -> str:
    """GitHub search query for open issues of repositories written in a language.

    Several labels are ORed (comma-separated in one `label:` qualifier).
    `min_reactions` counts every reaction, not only thumbs up. A non-positive
    `min_reactions` or `created_within_days` leaves that qualifier out.
    """
    query = f"is:issue is:open archived:false language:{language}"
    parsed = parse_labels(labels)
    if parsed:
        query += " label:" + ",".join(
            label if _PLAIN_LABEL_RE.match(label) else f'"{label}"' for label in parsed
        )
    if min_reactions > 0:
        query += f" reactions:>={min_reactions}"
    if created_within_days and created_within_days > 0:
        today = today or datetime.now(timezone.utc).date()
        query += f" created:>{today - timedelta(days=created_within_days):%Y-%m-%d}"
    if len(query) > MAX_QUERY_LENGTH:
        raise ValueError(
            f"GitHub search query is {len(query)} characters (max {MAX_QUERY_LENGTH}); "
            "use fewer labels"
        )
    return query


def build_search_query(
    language: str,
    *,
    created_within_days: Optional[int] = None,
    pushed_within_days: Optional[int] = None,
    min_stars: Optional[int] = None,
    max_stars: Optional[int] = None,
    exclude_forks: bool = False,
    exclude_archived: bool = False,
    repo_topics: Sequence[str] = (),
    exclude_junk: bool = False,
    help_wanted: str = "off",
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

    `exclude_forks` adds `fork:false`, `exclude_archived` adds `archived:false`
    and each of `repo_topics` adds a `topic:` qualifier (several topics are
    ANDed by GitHub: the repository must have all of them). `exclude_junk` adds
    `template:false mirror:false`; the rest of the junk rules (awesome-lists,
    courses, dotfiles...) can't be expressed as qualifiers within the 256
    character limit and are applied to the results instead.

    `help_wanted` keeps repositories with open issues labelled `help wanted`
    (`help-wanted-issues:>0`) and/or `good first issue` (`good-first-issues:>0`);
    "both" requires the two. GitHub counts only labels with exactly those names.
    """
    if help_wanted not in HELP_WANTED_QUALIFIERS:
        raise ValueError(
            f"help_wanted must be one of {', '.join(HELP_WANTED_QUALIFIERS)}; got {help_wanted!r}"
        )
    today = today or datetime.now(timezone.utc).date()
    if min_stars is None and max_stars is None:
        stars = "stars:>50"
    else:
        low = max(min_stars or 0, 0)
        stars = f"stars:{low}..{max_stars}" if max_stars and max_stars > 0 else f"stars:>={low}"
    query = f"language:{language} {stars}"
    if exclude_forks:
        query += " fork:false"
    if exclude_archived:
        query += " archived:false"
    if exclude_junk:
        query += " template:false mirror:false"
    for topic in parse_repo_topics(repo_topics):
        query += f" topic:{topic}"
    query += HELP_WANTED_QUALIFIERS[help_wanted]
    if created_within_days and created_within_days > 0:
        query += f" created:>{today - timedelta(days=created_within_days):%Y-%m-%d}"
    if pushed_within_days and pushed_within_days > 0:
        query += f" pushed:>{today - timedelta(days=pushed_within_days):%Y-%m-%d}"
    if len(query) > MAX_QUERY_LENGTH:
        raise ValueError(
            f"GitHub search query is {len(query)} characters (max {MAX_QUERY_LENGTH}); "
            "use fewer topics"
        )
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
        self._secondary_strikes = 0  # secondary limits hit in a row

    def _get(self, path: str, params: Optional[dict] = None) -> dict | list:
        url = f"{GITHUB_API_BASE}{path}"
        response = self._session.get(url, params=params, timeout=30)
        self._check_rate_limit(response)
        response.raise_for_status()
        return response.json()

    def _check_rate_limit(self, response: requests.Response) -> None:
        """Wait out a rate limit and raise `RateLimitError`; warn when running low.

        GitHub answers 403 or 429. The primary limit has `Remaining: 0` and a
        reset time; the secondary one may send `Retry-After`, or only say
        "secondary rate limit" in the body (then the wait backs off: 60 s, 120 s,
        ... up to 300 s while hits come in a row). A 403 with none of these is a
        permission problem and is left to `raise_for_status`.
        """
        headers = response.headers
        remaining = int(headers.get("X-RateLimit-Remaining", 1))
        reset_ts = int(headers.get("X-RateLimit-Reset", 0))
        retry_after = headers.get("Retry-After")
        secondary = is_secondary_rate_limit(response)

        if response.status_code == 429 or (
            response.status_code == 403
            and (remaining == 0 or retry_after is not None or secondary)
        ):
            if retry_after is not None:
                wait_seconds = int(retry_after)
            elif remaining == 0:
                wait_seconds = max(reset_ts - int(time.time()), 0) + 5
            elif secondary:
                wait_seconds = min(
                    SECONDARY_LIMIT_WAIT_SECONDS * 2**self._secondary_strikes,
                    SECONDARY_LIMIT_MAX_WAIT_SECONDS,
                )
            else:
                wait_seconds = 60
            if secondary:
                self._secondary_strikes += 1
            logger.warning(
                "GitHub %srate limit reached. Waiting %d seconds.",
                "secondary " if secondary else "", wait_seconds,
            )
            time.sleep(wait_seconds)
            raise RateLimitError("Rate limit hit; caller should retry.")
        if response.status_code < 400:
            self._secondary_strikes = 0

        # Relative to the limit: the search API only allows 10 to 30 a minute.
        limit = int(headers.get("X-RateLimit-Limit", 0))
        threshold = min(50, limit // 5) if limit else 50
        if remaining < threshold:
            logger.info("GitHub rate limit low: %d requests remaining.", remaining)

    def _search(self, path: str, params: dict) -> dict:
        """A search call, retried once after a rate limit (`_get` already waited)."""
        try:
            return self._paced_get(path, params)
        except RateLimitError:
            return self._paced_get(path, params)

    def _paced_get(self, path: str, params: dict) -> dict:
        """`_get` for the search API, one at a time across the process.

        GitHub's secondary limit trips on bursts of expensive searches (issue
        search above all) even with quota left, and then blocks the token for
        minutes. Waiting `github_search_min_interval_seconds` between the end of
        one search and the start of the next keeps the bursts away.
        """
        global _last_search_finished
        with _search_pace_lock:
            wait = _last_search_finished + settings.github_search_min_interval_seconds - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            try:
                return self._get(path, params=params)
            finally:
                _last_search_finished = time.monotonic()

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
        exclude_forks: bool = False,
        exclude_archived: bool = False,
        repo_topics: Sequence[str] = (),
        exclude_junk: bool = False,
        help_wanted: str = "off",
    ) -> dict:
        params = {
            "q": build_search_query(
                language,
                created_within_days=created_within_days,
                pushed_within_days=pushed_within_days,
                min_stars=min_stars,
                max_stars=max_stars,
                exclude_forks=exclude_forks,
                exclude_archived=exclude_archived,
                repo_topics=repo_topics,
                exclude_junk=exclude_junk,
                help_wanted=help_wanted,
            ),
            "sort": "stars",
            "order": "desc",
            "per_page": min(per_page, 100),
            "page": page,
        }
        return self._search("/search/repositories", params)

    def search_repositories_by_query(self, query: str, per_page: int = 1) -> dict:
        """A ready-made repository query, the most starred first."""
        params = {"q": query, "sort": "stars", "order": "desc", "per_page": min(per_page, 100)}
        return self._search("/search/repositories", params)

    def search_issues(
        self,
        language: str,
        *,
        labels: Sequence[str],
        min_reactions: int = 0,
        created_within_days: Optional[int] = None,
        per_page: int = 100,
    ) -> dict:
        """Open issues of a language, the most thumbs-up first."""
        params = {
            "q": build_issue_search_query(
                language,
                labels=labels,
                min_reactions=min_reactions,
                created_within_days=created_within_days,
            ),
            "sort": "reactions-+1",
            "order": "desc",
            "per_page": min(per_page, 100),
        }
        return self._search("/search/issues", params)

    def get_readme_size(self, full_name: str) -> int:
        """Size in bytes of a repository's README, 0 when it has none.

        Search results don't say anything about the README, so this costs one
        call. It never sleeps on the rate limit (unlike `_get`): it raises
        `RateLimitError` instead and lets the caller decide.
        """
        response = self._session.get(
            f"{GITHUB_API_BASE}/repos/{full_name}/readme", timeout=30
        )
        if response.status_code == 404:
            return 0
        if response.status_code in (403, 429) and response.headers.get("X-RateLimit-Remaining") == "0":
            raise RateLimitError("Rate limit reached while checking a README.")
        response.raise_for_status()
        return int(response.json().get("size") or 0)

    def get_repository(self, owner: str, repo: str) -> dict:
        return self._get(f"/repos/{owner}/{repo}")

    def get_rate_limit_status(self) -> dict:
        return self._get("/rate_limit")
