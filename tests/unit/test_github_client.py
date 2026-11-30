from datetime import date
from unittest.mock import MagicMock, patch

import pytest
from pydantic import ValidationError

from collector import pipeline
from collector.github_client import GitHubClient, build_search_query, parse_repo_topics
from config.settings import Settings

TODAY = date(2026, 11, 30)


def test_plain_query_is_the_popular_one():
    assert build_search_query("python", today=TODAY) == "language:python stars:>50"


def test_forks_and_archived_repositories_can_be_excluded():
    query = build_search_query(
        "python", exclude_forks=True, exclude_archived=True, today=TODAY
    )
    assert query == "language:python stars:>50 fork:false archived:false"
    assert build_search_query("python", exclude_forks=True, today=TODAY).endswith("fork:false")
    assert "archived" not in build_search_query("python", exclude_forks=True, today=TODAY)


def test_topics_become_topic_qualifiers():
    query = build_search_query("python", repo_topics=["cli", "machine-learning"], today=TODAY)
    assert query == "language:python stars:>50 topic:cli topic:machine-learning"


def test_the_full_rising_query():
    query = build_search_query(
        "python", created_within_days=365, pushed_within_days=30,
        min_stars=50, max_stars=1000, exclude_forks=True, exclude_archived=True,
        repo_topics=["cli"], today=TODAY,
    )
    assert query == (
        "language:python stars:50..1000 fork:false archived:false topic:cli "
        "created:>2025-11-30 pushed:>2026-10-31"
    )


def test_topics_are_normalised_and_cannot_inject_qualifiers():
    assert parse_repo_topics("CLI, ai ,cli,,bad topic,x:y,\"q\"") == ["cli", "ai"]
    assert parse_repo_topics(["Rust", " web-assembly "]) == ["rust", "web-assembly"]
    assert parse_repo_topics("") == [] and parse_repo_topics(None) == []
    query = build_search_query("go", repo_topics=["cli stars:>0", "ok"], today=TODAY)
    assert query == "language:go stars:>50 topic:ok"


def test_query_longer_than_githubs_limit_is_refused():
    topics = [f"topic-number-{i:02d}" for i in range(20)]
    with pytest.raises(ValueError, match="fewer topics"):
        build_search_query("python", repo_topics=topics, today=TODAY)


def test_created_and_pushed_windows_become_date_filters():
    query = build_search_query(
        "python", created_within_days=365, pushed_within_days=30, today=TODAY
    )
    assert query == "language:python stars:>50 created:>2025-11-30 pushed:>2026-10-31"


def test_each_filter_works_on_its_own():
    assert build_search_query("go", created_within_days=90, today=TODAY).endswith(
        "created:>2026-09-01"
    )
    query = build_search_query("go", pushed_within_days=7, today=TODAY)
    assert query.endswith("pushed:>2026-11-23") and "created:" not in query


@pytest.mark.parametrize("value", [None, 0, -5])
def test_empty_or_non_positive_window_leaves_the_filter_out(value):
    query = build_search_query(
        "rust", created_within_days=value, pushed_within_days=value, today=TODAY
    )
    assert query == "language:rust stars:>50"


def _search(**kwargs):
    client = GitHubClient(token="t")
    with patch.object(client, "_get", return_value={"items": []}) as mock_get:
        client.search_repositories("python", per_page=5, **kwargs)
    return mock_get.call_args


def test_search_sends_the_date_filters_and_keeps_sorting_by_stars():
    call = _search(created_within_days=365, pushed_within_days=30)
    params = call.kwargs["params"]
    assert call.args[0] == "/search/repositories"
    assert "created:>" in params["q"] and "pushed:>" in params["q"]
    assert params["sort"] == "stars" and params["order"] == "desc"
    assert params["per_page"] == 5


def test_search_sends_the_star_range():
    q = _search(min_stars=50, max_stars=1000).kwargs["params"]["q"]
    assert "stars:50..1000" in q and "stars:>50" not in q


def test_search_sends_fork_archived_and_topic_filters():
    q = _search(exclude_forks=True, exclude_archived=True, repo_topics=["cli"]).kwargs["params"]["q"]
    assert "fork:false" in q and "archived:false" in q and "topic:cli" in q


def test_search_without_windows_is_unchanged():
    assert _search().kwargs["params"]["q"] == "language:python stars:>50"


def test_main_collector_still_asks_for_the_popular_query():
    """Rankings/reports rely on the all-time top by stars: no date filters there."""
    client = MagicMock()
    client.search_repositories.return_value = {"items": []}
    with patch.object(pipeline, "SessionLocal", return_value=MagicMock()):
        pipeline.collect_language("python", client=client)
    kwargs = client.search_repositories.call_args.kwargs
    for key in (
        "created_within_days", "pushed_within_days", "min_stars", "max_stars",
        "exclude_forks", "exclude_archived", "repo_topics",
    ):
        assert key not in kwargs


def test_windows_default_to_a_year_and_a_month_and_reject_negatives():
    settings = Settings()
    assert settings.signals_github_created_within_days == 365
    assert settings.signals_github_pushed_within_days == 30
    assert Settings(signals_github_created_within_days=0).signals_github_created_within_days == 0
    for field in ("signals_github_created_within_days", "signals_github_pushed_within_days"):
        with pytest.raises(ValidationError):
            Settings(**{field: -1})


def test_star_range_defaults_and_validation():
    settings = Settings()
    assert (settings.signals_github_min_stars, settings.signals_github_max_stars) == (50, 1000)
    assert Settings(signals_github_max_stars=0).signals_github_max_stars == 0  # no upper bound
    assert Settings(signals_github_min_stars=1000, signals_github_max_stars=1000)
    with pytest.raises(ValidationError):
        Settings(signals_github_min_stars=2000, signals_github_max_stars=1000)
    with pytest.raises(ValidationError):
        Settings(signals_github_min_stars=-1)


def test_fork_archived_and_topic_defaults():
    settings = Settings()
    assert settings.signals_github_exclude_forks is True
    assert settings.signals_github_exclude_archived is True
    assert settings.signals_github_topics == ""
