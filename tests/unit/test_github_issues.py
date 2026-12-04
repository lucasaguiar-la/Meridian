from datetime import date, datetime, timezone
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy.dialects import postgresql

from collector.github_client import (
    GitHubClient,
    RateLimitError,
    build_issue_search_query,
    parse_labels,
)
from collector.signals import pipeline
from collector.signals.base import Signal, SignalType
from collector.signals.sources import GitHubIssuesSource
from collector.signals.sources.github_issues import repository_of
from config.settings import Settings

TODAY = date(2026, 12, 4)


def _issue(number, repo="o/r", thumbs=10, total=None, comments=0, **extra):
    return {
        "html_url": f"https://github.com/{repo}/issues/{number}",
        "title": f"issue {number}",
        "state": "open",
        "created_at": "2026-05-01T10:00:00Z",
        "labels": [{"name": "enhancement"}],
        "reactions": {"+1": thumbs, "total_count": thumbs if total is None else total},
        "comments": comments,
        "user": {"type": "User"},
        **extra,
    }


def _source(items, **kwargs):
    client = MagicMock()
    client.search_issues.return_value = {"items": items}
    kwargs.setdefault("max_per_repo", 0)
    return GitHubIssuesSource(client=client, **kwargs), client


def _numbers(signals):
    return [int(s.url.rsplit("/", 1)[1]) for s in signals]


# --- query and client -------------------------------------------------------

def test_query_ors_labels_and_adds_floor_and_window():
    query = build_issue_search_query(
        "python", labels=["enhancement", "feature request"],
        min_reactions=5, created_within_days=365, today=TODAY,
    )
    assert query == (
        'is:issue is:open archived:false language:python '
        'label:enhancement,"feature request" reactions:>=5 created:>2025-12-04'
    )


def test_query_leaves_out_zeroed_filters():
    query = build_issue_search_query("go", labels=["feature"], min_reactions=0, created_within_days=0)
    assert query == "is:issue is:open archived:false language:go label:feature"


def test_labels_are_cleaned_and_cannot_break_out_of_quotes():
    assert parse_labels(' Feature , feature,type: feature,a" is:closed \\,,') == [
        "Feature", "type: feature", "a is:closed",
    ]
    query = build_issue_search_query("go", labels=['a" is:closed'])
    assert query.endswith('label:"a is:closed"')


def test_query_longer_than_githubs_limit_is_refused():
    with pytest.raises(ValueError, match="fewer labels"):
        build_issue_search_query("go", labels=[f"label-number-{i}" for i in range(30)])


def test_search_issues_sorts_by_thumbs_up():
    client = GitHubClient(token="x")
    with patch.object(client, "_get", return_value={"items": []}) as get:
        client.search_issues("python", labels=["enhancement"])
    path, params = get.call_args.args[0], get.call_args.kwargs["params"]
    assert path == "/search/issues"
    assert params["sort"] == "reactions-+1" and params["order"] == "desc"
    assert params["per_page"] == 100


def _http(status, headers):
    response = MagicMock()
    response.status_code, response.headers = status, headers
    return response


@pytest.mark.parametrize(
    "status, headers, waited",
    [
        (429, {"Retry-After": "7"}, 7),
        (403, {"Retry-After": "7", "X-RateLimit-Remaining": "3"}, 7),
        (429, {}, 60),
        (403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "0"}, 5),
    ],
)
def test_rate_limits_are_waited_out(status, headers, waited):
    with patch("time.sleep") as sleep, pytest.raises(RateLimitError):
        GitHubClient(token="x")._check_rate_limit(_http(status, headers))
    sleep.assert_called_once_with(waited)


def test_a_plain_403_is_not_a_rate_limit():
    with patch("time.sleep") as sleep:
        GitHubClient(token="x")._check_rate_limit(_http(403, {"X-RateLimit-Remaining": "20"}))
    sleep.assert_not_called()


def test_low_quota_is_judged_against_the_limit(caplog):
    client = GitHubClient(token="x")
    with caplog.at_level("INFO", logger="meridian.collector"):
        client._check_rate_limit(_http(200, {"X-RateLimit-Limit": "30", "X-RateLimit-Remaining": "20"}))
        assert "low" not in caplog.text
        client._check_rate_limit(_http(200, {"X-RateLimit-Limit": "30", "X-RateLimit-Remaining": "3"}))
    assert "low" in caplog.text


def test_search_is_retried_only_once_after_a_rate_limit():
    client = GitHubClient(token="x")
    with patch.object(client, "_get", side_effect=[RateLimitError(), {"items": [1]}]):
        assert client.search_issues("go", labels=["feature"]) == {"items": [1]}
    with patch.object(client, "_get", side_effect=RateLimitError()) as get:
        with pytest.raises(RateLimitError):
            client.search_issues("go", labels=["feature"])
    assert get.call_count == 2


# --- source -----------------------------------------------------------------

def test_issue_becomes_a_pain_signal():
    source, _ = _source([_issue(1, thumbs=12, total=15, comments=4)])
    [signal] = source.fetch_topic("python", 5)
    assert signal.source == "github_issues" and signal.type is SignalType.PAIN
    assert signal.title == "issue 1" and signal.tags == ("python", "enhancement")
    assert (signal.metric, signal.metric_label) == (12, "thumbs_up")
    assert (signal.reactions_total, signal.comments_count) == (15, 4)
    assert signal.topic == "python"
    assert signal.published_at == datetime(2026, 5, 1, 10, tzinfo=timezone.utc)


def test_bots_pull_requests_and_closed_issues_are_dropped():
    source, _ = _source([
        _issue(1, user={"type": "Bot"}),
        _issue(2, pull_request={}),
        _issue(3, state="closed"),
        _issue(4),
    ])
    assert _numbers(source.fetch_topic("go", 10)) == [4]


def test_selection_alternates_between_thumbs_up_and_engagement():
    source, _ = _source([
        _issue(1, thumbs=100),
        _issue(2, thumbs=90),
        _issue(3, thumbs=5, comments=500),
        _issue(4, thumbs=6, comments=400),
    ])
    assert _numbers(source.fetch_topic("go", 4)) == [1, 3, 2, 4]


def test_one_repository_cannot_take_over_the_list():
    items = [_issue(i, repo="big/one", thumbs=100 - i) for i in range(1, 6)]
    items.append(_issue(9, repo="small/two", thumbs=6))
    capped, _ = _source(items, max_per_repo=3)
    assert sorted(_numbers(capped.fetch_topic("rust", 10))) == [1, 2, 3, 9]
    uncapped, _ = _source(items, max_per_repo=0)
    assert len(uncapped.fetch_topic("rust", 10)) == 6


def test_empty_search_warns_with_the_query(caplog):
    source, _ = _source([], labels=["enhancement"])
    with caplog.at_level("WARNING", logger="meridian.signals"):
        assert source.fetch_topic("go", 5) == []
    assert "label:enhancement" in caplog.text


def test_source_passes_its_filters_to_the_search():
    source, client = _source([], labels=["a"], min_reactions=0, created_within_days=30)
    source.fetch_topic("go", 5)
    client.search_issues.assert_called_once_with(
        "go", per_page=100, labels=["a"], min_reactions=0, created_within_days=30
    )


def test_repository_comes_from_the_issue_url():
    assert repository_of("https://github.com/owner/repo/issues/12") == "owner/repo"


def test_defaults_and_validation():
    cfg = Settings(_env_file=None)
    assert cfg.signals_github_issues_min_reactions == 5
    assert cfg.signals_github_issues_created_within_days == 365
    assert cfg.signals_github_issues_max_per_repo == 3
    assert "feature request" in parse_labels(cfg.signals_github_issues_labels)
    with pytest.raises(ValueError):
        Settings(_env_file=None, signals_github_issues_min_reactions=-1)


# --- pipeline ---------------------------------------------------------------

def _signal(**kwargs):
    return Signal(
        source="github_issues", type=SignalType.PAIN, title="t",
        url="https://github.com/o/r/issues/1", tags=("go",), metric=1,
        published_at=datetime(2026, 5, 1, tzinfo=timezone.utc), **kwargs,
    )


def test_merge_keeps_the_engagement_counts():
    [merged] = pipeline.merge_signals(
        [_signal(reactions_total=7), _signal(reactions_total=9, comments_count=2)]
    )
    assert (merged.reactions_total, merged.comments_count) == (9, 2)
    [unknown] = pipeline.merge_signals([_signal(), _signal()])
    assert unknown.reactions_total is None and unknown.comments_count is None


def test_upsert_writes_and_refreshes_the_engagement_counts():
    db = MagicMock()
    db.execute.return_value = []
    pipeline._upsert_signals(db, [_signal(reactions_total=7, comments_count=2)])
    sql = str(db.execute.call_args.args[0].compile(dialect=postgresql.dialect()))
    assert "reactions_total = excluded.reactions_total" in sql
    assert "comments_count = excluded.comments_count" in sql
