from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from collector.signals.base import Signal, SignalSource, SignalType, SourceError
from collector.signals.sources import GitHubSource, RedditSource, StackOverflowSource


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
            }
        ]
    }
    [signal] = GitHubSource(client=client).fetch_topic("python", 5)

    client.search_repositories.assert_called_once_with(language="python", per_page=5)
    assert signal.source == "github"
    assert signal.type is SignalType.TREND
    assert signal.title == "octocat/hello — A demo"
    assert signal.url == "https://github.com/octocat/hello"
    assert signal.tags == ("python", "cli")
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
