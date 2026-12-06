from datetime import date, datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest
import requests
from fastapi import HTTPException

from api.routers import free_space as router
from api.schemas.free_space import FreeSpaceRequest
from api.security import require_admin
from collector.free_space import check_free_space
from collector.github_client import (
    RateLimitError,
    build_keyword_query,
    normalize_keyword,
)
from config.settings import settings
from db.models import KeywordCheck

T0 = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)


def _page(total, name=None, stars=0, pushed="2026-11-30T10:00:00Z"):
    items = []
    if name:
        items.append({
            "full_name": name, "html_url": f"https://github.com/{name}",
            "stargazers_count": stars, "pushed_at": pushed,
        })
    return {"total_count": total, "items": items}


def _client(everything, active):
    client = MagicMock()
    client.search_repositories_by_query.side_effect = [everything, active]
    return client


def _rows(db):
    return db.query(KeywordCheck).order_by(KeywordCheck.id).all()


# --- keyword and query -------------------------------------------------------

def test_keyword_is_normalised():
    assert normalize_keyword('  Invoice   "Generator" ') == "invoice generator"
    assert normalize_keyword("c++") == "c++"


def test_keyword_cannot_inject_qualifiers_or_break_the_quotes():
    keyword = normalize_keyword('x" stars:>1000 user:octocat \\ \x00')
    assert '"' not in keyword and ":" not in keyword and "\\" not in keyword
    query = build_keyword_query('x" is:private')
    assert query.count('"') == 2 and "is:private" not in query


@pytest.mark.parametrize("raw", ["", "   ", None, '"" :'])
def test_empty_keyword_is_refused(raw):
    with pytest.raises(ValueError, match="empty"):
        normalize_keyword(raw)


def test_too_long_keyword_is_refused():
    with pytest.raises(ValueError, match="at most"):
        normalize_keyword("a" * 61)
    assert normalize_keyword("a" * 60) == "a" * 60


def test_queries_for_all_and_active_repositories():
    assert build_keyword_query("Invoice Generator") == (
        '"invoice generator" in:name,description,topics fork:false'
    )
    assert build_keyword_query("invoice", active_since=date(2025, 12, 6)) == (
        '"invoice" in:name,description,topics fork:false archived:false pushed:>2025-12-06'
    )


# --- check_free_space --------------------------------------------------------

def test_check_counts_and_keeps_the_biggest_competitors(db_session):
    client = _client(_page(15626, "a/old", 6411), _page(900, "b/live", 1135))
    result = check_free_space(db_session, "Invoice Generator", client=client, now=T0)

    assert (result.keyword, result.total_repos, result.active_repos) == ("invoice generator", 15626, 900)
    assert (result.top.full_name, result.top.stars) == ("a/old", 6411)
    assert (result.top_active.full_name, result.top_active.stars) == ("b/live", 1135)
    assert result.top_active.url == "https://github.com/b/live" and result.cached is False

    queries = [c.args[0] for c in client.search_repositories_by_query.call_args_list]
    assert "pushed" not in queries[0]
    assert "archived:false pushed:>2025-12-06" in queries[1]  # 365 days before T0

    [row] = _rows(db_session)
    assert (row.keyword, row.total_repos, row.active_repos, row.top_name) == (
        "invoice generator", 15626, 900, "a/old",
    )
    assert row.check_date == T0.date() and row.active_days == 365


def test_a_recent_check_is_answered_from_the_stored_result(db_session):
    check_free_space(db_session, "invoice", client=_client(_page(5, "a/b", 9), _page(3)), now=T0)
    client = MagicMock()
    again = check_free_space(db_session, " INVOICE ", client=client, now=T0 + timedelta(hours=23))
    client.search_repositories_by_query.assert_not_called()
    assert again.cached is True and again.total_repos == 5 and again.top.stars == 9
    assert again.top_active is None  # an empty group stays empty after the round trip


def test_an_old_check_is_redone_and_the_history_grows(db_session):
    check_free_space(db_session, "invoice", client=_client(_page(5), _page(3)), now=T0)
    later = check_free_space(
        db_session, "invoice", client=_client(_page(7), _page(4)), now=T0 + timedelta(hours=25)
    )
    assert later.cached is False and later.total_repos == 7
    assert [r.total_repos for r in _rows(db_session)] == [5, 7]


def test_refresh_rewrites_the_row_of_the_same_day(db_session):
    check_free_space(db_session, "invoice", client=_client(_page(5), _page(3)), now=T0)
    refreshed = check_free_space(
        db_session, "invoice", client=_client(_page(8, "a/b", 2), _page(6)),
        refresh=True, now=T0 + timedelta(hours=1),
    )
    assert refreshed.cached is False and refreshed.total_repos == 8
    [row] = _rows(db_session)
    assert (row.total_repos, row.top_name) == (8, "a/b")


def test_the_stored_result_is_not_reused_when_the_active_window_changed(db_session, monkeypatch):
    check_free_space(db_session, "invoice", client=_client(_page(5), _page(3)), now=T0)
    monkeypatch.setattr(settings, "free_space_active_days", 90)
    redone = check_free_space(
        db_session, "invoice", client=_client(_page(5), _page(1)), now=T0 + timedelta(hours=1)
    )
    assert redone.cached is False and redone.active_repos == 1 and redone.active_days == 90


def test_an_unusable_keyword_never_reaches_github(db_session):
    client = MagicMock()
    with pytest.raises(ValueError):
        check_free_space(db_session, "  ", client=client)
    client.search_repositories_by_query.assert_not_called()


# --- endpoint ----------------------------------------------------------------

def _post(db, keyword="invoice", refresh=False):
    return router.run_free_space_check(FreeSpaceRequest(keyword=keyword, refresh=refresh), db=db)


def test_post_is_protected_by_require_admin():
    [route] = [r for r in router.router.routes if "POST" in r.methods]
    assert require_admin in [d.call for d in route.dependant.dependencies]
    [get_route] = [r for r in router.router.routes if "GET" in r.methods]
    assert require_admin not in [d.call for d in get_route.dependant.dependencies]


def test_post_returns_the_check(db_session, monkeypatch):
    monkeypatch.setattr(
        router, "check_free_space",
        lambda db, keyword, refresh: check_free_space(
            db, keyword, client=_client(_page(10, "a/b", 3), _page(2)), refresh=refresh, now=T0
        ),
    )
    out = _post(db_session)
    assert (out.keyword, out.total_repos, out.top.full_name, out.cached) == ("invoice", 10, "a/b", False)


@pytest.mark.parametrize(
    "error, status",
    [
        (ValueError("keyword must not be empty"), 422),
        (RateLimitError(), 429),
        (requests.ConnectionError("down"), 502),
        (requests.HTTPError("401 Unauthorized"), 502),
    ],
)
def test_post_maps_failures_to_http_errors(db_session, monkeypatch, error, status):
    def boom(db, keyword, refresh):
        raise error

    monkeypatch.setattr(router, "check_free_space", boom)
    with pytest.raises(HTTPException) as caught:
        _post(db_session)
    assert caught.value.status_code == status
    if status == 429:
        assert caught.value.headers["Retry-After"] == "60"


def test_history_lists_newest_first_and_filters_by_keyword(db_session):
    for day, (keyword, total) in enumerate([("invoice", 1), ("crm", 2), ("invoice", 3)]):
        check_free_space(
            db_session, keyword, client=_client(_page(total, "a/b", 4), _page(total)),
            now=T0 + timedelta(days=day),
        )
    everything = router.free_space_history(keyword=None, limit=50, db=db_session)
    assert [(c.keyword, c.total_repos) for c in everything.data] == [
        ("invoice", 3), ("crm", 2), ("invoice", 1),
    ]
    only = router.free_space_history(keyword=" Invoice ", limit=1, db=db_session)
    assert [c.total_repos for c in only.data] == [3] and only.data[0].top.full_name == "a/b"
    assert all(c.cached is False for c in everything.data)
    with pytest.raises(HTTPException) as caught:
        router.free_space_history(keyword='"', limit=5, db=db_session)
    assert caught.value.status_code == 422
