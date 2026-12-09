from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from collector.signals.base import Signal, SignalSource, SignalType, SourceError
from collector.signals.sources import (
    DevToSource,
    GitHubSource,
    HackerNewsSource,
    RedditSource,
    StackOverflowSource,
)
from collector.signals.sources.hackernews import title_matches


def _response(payload):
    resp = MagicMock()
    resp.json.return_value = payload
    resp.raise_for_status.return_value = None
    return resp


def test_signal_requires_timezone_aware_date():
    with pytest.raises(ValueError):
        Signal(
            source="x", type=SignalType.TREND, title="t", url="u",
            tags=(), metric=1, published_at=datetime(2026, 1, 1),
        )


def test_github_source_maps_repositories_to_trend_signals():
    client = MagicMock()
    client.search_repositories.return_value = {
        "items": [
            {
                "full_name": "octocat/hello",
                "description": "A demo",
                "html_url": "https://github.com/octocat/hello",
                "topics": ["cli", "python"],
                "stargazers_count": 1234,
                "pushed_at": "2026-11-20T10:00:00Z",
                "license": {"key": "mit"},
            }
        ]
    }
    source = GitHubSource(
        client=client, created_within_days=365, pushed_within_days=30,
        min_stars=50, max_stars=1000, exclude_forks=True, exclude_archived=True,
        repo_topics=["cli"], exclude_junk=True, min_readme_bytes=0, blocklist_top_n=0,
    )
    [signal] = source.fetch_topic("python", 5)

    client.search_repositories.assert_called_once_with(
        language="python", per_page=25, created_within_days=365, pushed_within_days=30,
        min_stars=50, max_stars=1000, exclude_forks=True, exclude_archived=True,
        repo_topics=["cli"], exclude_junk=True, help_wanted="off",
    )
    assert signal.source == "github"
    assert signal.type is SignalType.TREND
    assert signal.title == "octocat/hello — A demo"
    assert signal.url == "https://github.com/octocat/hello"
    assert signal.tags == ("python", "cli")
    assert signal.themes == ("cli",)  # the language is its own axis, not a theme
    assert signal.metric == 1234 and signal.metric_label == "stars"
    assert signal.topic == "python"
    assert signal.published_at == datetime(2026, 11, 20, 10, 0, tzinfo=timezone.utc)


def test_stackoverflow_source_maps_questions_and_sends_params():
    source = StackOverflowSource(api_key="k", window_days=7)
    payload = {
        "items": [
            {
                "title": "Why is &quot;None&quot; falsy?",
                "link": "https://stackoverflow.com/q/1",
                "tags": ["python", "boolean"],
                "score": 42,
                "creation_date": 1763640000,
            }
        ]
    }
    with patch.object(source._session, "get", return_value=_response(payload)) as mock_get:
        [signal] = source.fetch_topic("python", 10)

    params = mock_get.call_args.kwargs["params"]
    assert params["tagged"] == "python" and params["site"] == "stackoverflow"
    assert params["pagesize"] == 10 and params["key"] == "k"
    assert signal.type is SignalType.QUESTION
    assert signal.title == 'Why is "None" falsy?'
    assert signal.tags == ("python", "boolean")
    assert signal.themes == ("boolean",)
    assert signal.metric == 42 and signal.metric_label == "score"
    assert signal.topic == "python"
    assert signal.published_at == datetime.fromtimestamp(1763640000, tz=timezone.utc)


def test_stackoverflow_omits_key_when_not_set():
    source = StackOverflowSource(api_key="", window_days=1)
    with patch.object(source._session, "get", return_value=_response({"items": []})) as mock_get:
        assert source.fetch_topic("go", 5) == []
    assert "key" not in mock_get.call_args.kwargs["params"]


def test_reddit_is_not_configured_without_credentials():
    assert not RedditSource(client_id="", client_secret="", subreddits=["programming"]).is_configured()
    assert RedditSource(client_id="a", client_secret="b", subreddits=["programming"]).is_configured()


def test_reddit_source_fetches_token_then_maps_posts_to_pain_signals():
    source = RedditSource(
        client_id="id", client_secret="secret", user_agent="test/1.0",
        subreddits=["programming", "rust"],
    )
    token = _response({"access_token": "tok", "expires_in": 3600})
    search = _response(
        {
            "data": {
                "children": [
                    {
                        "data": {
                            "title": "Borrow checker is so frustrating",
                            "permalink": "/r/rust/comments/abc/x/",
                            "subreddit": "rust",
                            "score": 310,
                            "created_utc": 1763640000,
                        }
                    }
                ]
            }
        }
    )
    with patch.object(source._session, "post", return_value=token), patch.object(
        source._session, "get", return_value=search
    ) as mock_get:
        [signal] = source.fetch_topic("rust", 10)

    call = mock_get.call_args
    assert "/r/programming+rust/search" in call.args[0]
    assert call.kwargs["headers"]["Authorization"] == "Bearer tok"
    assert call.kwargs["params"]["q"].startswith('"rust" (')
    assert signal.type is SignalType.PAIN
    assert signal.url == "https://www.reddit.com/r/rust/comments/abc/x/"
    assert signal.tags == ("rust",)
    assert signal.themes == ()  # a subreddit is not a theme
    assert signal.metric == 310 and signal.metric_label == "upvotes"
    assert signal.topic == "rust"


def test_reddit_uses_keyword_override_for_go():
    source = RedditSource(client_id="a", client_secret="b", subreddits=["golang"])
    token = _response({"access_token": "tok", "expires_in": 3600})
    with patch.object(source._session, "post", return_value=token), patch.object(
        source._session, "get", return_value=_response({"data": {"children": []}})
    ) as mock_get:
        source.fetch_topic("go", 5)
    assert mock_get.call_args.kwargs["params"]["q"].startswith('"golang" (')


class _FlakySource(SignalSource):
    name = "flaky"
    signal_type = SignalType.TREND

    def __init__(self, failing_topics):
        self.failing_topics = failing_topics

    def fetch_topic(self, topic, limit):
        if topic in self.failing_topics:
            raise RuntimeError("boom")
        return [
            Signal(
                source=self.name, type=self.signal_type, title=topic, url=f"https://x/{topic}",
                tags=(topic,), metric=1, published_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
            )
        ]


def test_fetch_isolates_failures_per_topic():
    signals = _FlakySource({"go"}).fetch(["python", "go", "rust"], 5)
    assert [s.title for s in signals] == ["python", "rust"]


def test_fetch_raises_only_when_every_topic_fails():
    with pytest.raises(SourceError):
        _FlakySource({"python", "go"}).fetch(["python", "go"], 5)


def test_stackoverflow_backoff_fails_the_topic_and_is_isolated():
    source = StackOverflowSource(api_key="", window_days=1)
    with patch.object(
        source._session, "get", return_value=_response({"items": [], "backoff": 10})
    ):
        with pytest.raises(RuntimeError, match="back off"):
            source.fetch_topic("python", 5)
        with pytest.raises(SourceError):  # every topic failed -> source-level error
            source.fetch(["python"], 5)


# --- Hacker News ---------------------------------------------------------------

def test_hackernews_maps_stories_to_trend_signals_with_discussion_url():
    source = HackerNewsSource(window_days=7)
    payload = {
        "hits": [
            {"objectID": "111", "title": "Show HN: A Rust web framework", "points": 250,
             "url": "https://example.com/a", "created_at_i": 1763640000},
            {"objectID": "222", "title": "Ask HN: Is Rust worth learning?", "points": None,
             "url": None, "created_at_i": 1763640100},
            {"objectID": "333", "title": "Trust in distributed systems", "points": 99,
             "url": "https://example.com/c", "created_at_i": 1763640200},
        ]
    }
    with patch.object(source._session, "get", return_value=_response(payload)) as mock_get:
        signals = source.fetch_topic("rust", 10)

    params = mock_get.call_args.kwargs["params"]
    assert params["query"] == "rust" and params["tags"] == "story"
    assert params["restrictSearchableAttributes"] == "title"
    assert params["numericFilters"].startswith("created_at_i>")
    assert [s.url for s in signals] == [
        "https://news.ycombinator.com/item?id=111",
        "https://news.ycombinator.com/item?id=222",  # no external url: still has a page
    ]  # "Trust" is not "rust"
    first = signals[0]
    assert first.source == "hackernews" and first.type is SignalType.TREND
    assert first.metric == 250 and first.metric_label == "points" and first.topic == "rust"
    assert first.published_at == datetime.fromtimestamp(1763640000, tz=timezone.utc)
    assert signals[1].metric == 0  # null points


def test_hackernews_respects_the_limit():
    source = HackerNewsSource(window_days=7)
    hits = [
        {"objectID": str(i), "title": f"Python tip {i}", "points": i, "created_at_i": 1763640000}
        for i in range(10)
    ]
    with patch.object(source._session, "get", return_value=_response({"hits": hits})):
        assert len(source.fetch_topic("python", 3)) == 3


def test_hackernews_title_matching_handles_ambiguous_languages():
    assert title_matches("Why I moved to C++ for games", "c++")
    assert not title_matches("The C programming language at 50", "c++")
    assert title_matches("Migrating to C# 13", "c#")
    assert title_matches("Go 1.23 released", "go")
    assert title_matches("Building a CLI in golang", "go")
    assert not title_matches("Let's go to the market", "go")
    assert not title_matches("Javascript fatigue", "java")
    assert title_matches("Java 23 is out", "java")


def test_hackernews_uses_keyword_override_for_go():
    source = HackerNewsSource(window_days=1)
    with patch.object(source._session, "get", return_value=_response({"hits": []})) as mock_get:
        source.fetch_topic("go", 5)
    assert mock_get.call_args.kwargs["params"]["query"] == "golang"


# --- dev.to ---------------------------------------------------------------------

def test_devto_maps_articles_filtering_by_tag_with_v1_header():
    source = DevToSource(window_days=7)
    payload = [
        {"title": "Python tricks", "url": "https://dev.to/a/python-tricks",
         "tag_list": ["python", "tutorial"], "public_reactions_count": 120,
         "published_timestamp": "2026-11-20T10:00:00Z"},
        {"title": "More Python", "url": "https://dev.to/b/more-python",
         "tags": "python, beginners", "public_reactions_count": None,
         "published_timestamp": "2026-11-21T10:00:00Z"},
    ]
    with patch.object(source._session, "get", return_value=_response(payload)) as mock_get:
        signals = source.fetch_topic("python", 10)

    assert source._session.headers["Accept"] == "application/vnd.forem.api-v1+json"
    params = mock_get.call_args.kwargs["params"]
    assert params["tag"] == "python" and params["top"] == 7 and params["per_page"] == 10
    first, second = signals
    assert first.source == "devto" and first.type is SignalType.TREND
    assert first.tags == ("python", "tutorial")
    assert first.themes == ()  # `tutorial` is generic
    assert first.metric == 120 and first.metric_label == "reactions"
    assert first.published_at == datetime(2026, 11, 20, 10, 0, tzinfo=timezone.utc)
    assert second.tags == ("python", "beginners")  # comma string accepted
    assert second.themes == ()
    assert second.metric == 0


def test_devto_maps_tags_that_differ_from_language_names():
    source = DevToSource(window_days=7)
    with patch.object(source._session, "get", return_value=_response([])) as mock_get:
        source.fetch_topic("c++", 5)
        assert mock_get.call_args.kwargs["params"]["tag"] == "cpp"
        source.fetch_topic("c#", 5)
        assert mock_get.call_args.kwargs["params"]["tag"] == "csharp"


def test_github_source_uses_the_configured_windows_by_default(monkeypatch):
    from config.settings import settings

    monkeypatch.setattr(settings, "signals_github_created_within_days", 90)
    monkeypatch.setattr(settings, "signals_github_pushed_within_days", 14)
    monkeypatch.setattr(settings, "signals_github_min_stars", 100)
    monkeypatch.setattr(settings, "signals_github_max_stars", 5000)
    monkeypatch.setattr(settings, "signals_github_exclude_forks", False)
    monkeypatch.setattr(settings, "signals_github_exclude_archived", True)
    monkeypatch.setattr(settings, "signals_github_topics", "CLI, ai ,bad topic")
    client = MagicMock()
    client.search_repositories.return_value = {"items": []}
    GitHubSource(client=client).fetch_topic("go", 3)
    client.search_repositories.assert_called_once_with(
        language="go", per_page=15, created_within_days=90, pushed_within_days=14,
        min_stars=100, max_stars=5000, exclude_forks=False, exclude_archived=True,
        repo_topics=["cli", "ai"],  # normalised; the invalid one is dropped
        exclude_junk=True, help_wanted="off",
    )


def test_github_source_can_turn_the_filters_off():
    client = MagicMock()
    client.search_repositories.return_value = {"items": []}
    GitHubSource(client=client, created_within_days=0, pushed_within_days=0).fetch_topic("go", 3)
    kwargs = client.search_repositories.call_args.kwargs
    assert kwargs["created_within_days"] == 0 and kwargs["pushed_within_days"] == 0


def _empty_github_source(**kwargs):
    client = MagicMock()
    client.search_repositories.return_value = {"items": [], "total_count": 0}
    return GitHubSource(client=client, **kwargs)


def test_empty_github_search_logs_a_warning_with_the_query(caplog):
    source = _empty_github_source(
        created_within_days=365, pushed_within_days=30, min_stars=50, max_stars=1000,
        exclude_forks=True, exclude_archived=True, repo_topics=[],
    )
    with caplog.at_level("WARNING", logger="meridian.signals"):
        assert source.fetch_topic("python", 5) == []
    [record] = [r for r in caplog.records if r.levelname == "WARNING"]
    message = record.getMessage()
    assert "no repositories" in message and "python" in message
    assert "language:python stars:50..1000 fork:false archived:false" in message
    assert "wider star range" in message


def test_empty_search_with_topics_explains_the_and_rule(caplog):
    source = _empty_github_source(
        min_stars=50, max_stars=1000, created_within_days=0, pushed_within_days=0,
        exclude_forks=True, exclude_archived=True, repo_topics=["cli", "ai"],
    )
    with caplog.at_level("WARNING", logger="meridian.signals"):
        source.fetch_topic("rust", 5)
    message = caplog.records[-1].getMessage()
    assert "topic:cli topic:ai" in message
    assert "ANDed" in message and "ALL of cli, ai" in message and "no topics" in message


def test_non_empty_github_search_does_not_warn(caplog):
    client = MagicMock()
    client.search_repositories.return_value = {
        "items": [{
            "full_name": "a/b", "description": "", "html_url": "https://github.com/a/b",
            "topics": [], "stargazers_count": 60, "pushed_at": "2026-11-20T10:00:00Z",
            "license": {"key": "mit"}, "name": "b",
        }]
    }
    source = GitHubSource(
        client=client, repo_topics=["cli"], min_readme_bytes=0, blocklist_top_n=0
    )
    with caplog.at_level("WARNING", logger="meridian.signals"):
        assert len(source.fetch_topic("python", 5)) == 1
    assert not [r for r in caplog.records if r.levelname == "WARNING"]
