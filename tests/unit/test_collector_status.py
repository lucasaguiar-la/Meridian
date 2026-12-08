from datetime import datetime, timedelta, timezone

from api.routers.collector import collector_status
from config.settings import Settings
from core.collector_status import get_sources_status, is_overdue
from db.models import CollectorRun

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def _cfg(**overrides):
    base = dict(
        collect_interval_hours=6,
        market_collect_interval_hours=24,
        signals_collect_interval_hours=6,
        signals_github_enabled=True,
        signals_stackoverflow_enabled=False,
        signals_reddit_enabled=False,
        adzuna_app_id="",
        adzuna_app_key="",
    )
    base.update(overrides)
    return Settings(**base)


def _run(db, id, source, started_ago_h, status="success", finished=True, **kw):
    started = NOW - timedelta(hours=started_ago_h)
    db.add(
        CollectorRun(
            id=id, source=source, started_at=started, status=status,
            finished_at=started + timedelta(minutes=5) if finished else None, **kw,
        )
    )
    db.commit()


def _by_source(entries):
    return {e["source"]: e for e in entries}


def test_never_run_sources(db_session):
    entries = _by_source(get_sources_status(db_session, now=NOW, cfg=_cfg()))
    assert set(entries) == {
        "github", "adzuna", "remoteok",
        "signals:github", "signals:github_issues", "signals:stackoverflow", "signals:reddit",
        "signals:hackernews", "signals:devto",
    }
    github = entries["github"]
    assert github["status"] == "never_run" and github["last_run"] is None
    assert github["next_run_estimate"] is None and github["overdue"] is False


def test_enabled_flags(db_session):
    entries = _by_source(get_sources_status(db_session, now=NOW, cfg=_cfg()))
    assert entries["github"]["enabled"] and entries["remoteok"]["enabled"]
    assert entries["signals:github"]["enabled"]
    assert not entries["signals:stackoverflow"]["enabled"]
    assert not entries["adzuna"]["enabled"]  # no credentials

    with_keys = _by_source(
        get_sources_status(db_session, now=NOW, cfg=_cfg(adzuna_app_id="a", adzuna_app_key="b"))
    )
    assert with_keys["adzuna"]["enabled"]


def test_last_run_last_success_and_estimate(db_session):
    _run(db_session, 1, "signals:github", 12, "success", items_collected=40)
    _run(db_session, 2, "signals:github", 1, "error", error_message="boom")

    entry = _by_source(get_sources_status(db_session, now=NOW, cfg=_cfg()))["signals:github"]
    assert entry["status"] == "error"
    assert entry["last_run"]["error_message"] == "boom"
    assert entry["last_success_at"] == NOW - timedelta(hours=12) + timedelta(minutes=5)
    assert entry["next_run_estimate"] == NOW - timedelta(hours=1) + timedelta(hours=6)
    assert entry["overdue"] is False


def test_overdue_rules():
    started = NOW - timedelta(hours=10)
    # interval 6h + tolerance max(30min, 1.5h) = 7.5h; 10h ago is overdue
    assert is_overdue(started, "success", 6, NOW) is True
    assert is_overdue(NOW - timedelta(hours=7), "success", 6, NOW) is False
    assert is_overdue(started, "running", 6, NOW) is False  # still in progress


def test_disabled_source_is_never_overdue(db_session):
    _run(db_session, 1, "signals:stackoverflow", 100, "success")
    entry = _by_source(get_sources_status(db_session, now=NOW, cfg=_cfg()))["signals:stackoverflow"]
    assert entry["enabled"] is False and entry["overdue"] is False


def test_endpoint_keeps_last_run_as_latest_github_run(db_session):
    _run(db_session, 1, "github", 3, "success", language="python", repos_collected=100)
    _run(db_session, 2, "github", 2, "success", language="go", repos_collected=50)
    _run(db_session, 3, "signals:github", 0.5, "error")  # newer, but not GitHub

    result = collector_status(db=db_session)
    assert result["last_run"]["language"] == "go"
    assert result["last_run"]["repos_collected"] == 50
    assert {e["source"] for e in result["sources"]} >= {"github", "signals:github"}


def test_endpoint_without_runs(db_session):
    result = collector_status(db=db_session)
    assert result["last_run"] is None and result["status"] == "never_run"
    assert len(result["sources"]) == 9


def test_github_breaks_down_by_language(db_session):
    cfg = _cfg(languages="python,go,rust")
    _run(db_session, 1, "github", 7, "error", language="python", error_message="old")
    _run(db_session, 2, "github", 1.2, "success", language="python", items_collected=100)
    _run(db_session, 3, "github", 1.1, "error", language="go", error_message="403")
    _run(db_session, 4, "github", 1.0, "success", language="java")  # no longer configured

    entry = _by_source(get_sources_status(db_session, now=NOW, cfg=cfg))["github"]
    langs = {r["language"]: r for r in entry["languages"]}
    assert list(langs) == ["python", "go"]  # configured order; rust never ran
    assert langs["python"]["status"] == "success" and langs["python"]["items_collected"] == 100
    assert langs["go"]["error_message"] == "403"
    # The latest row alone (java/go) would read as success/error; the cycle is partial.
    assert entry["status"] == "partial"
    assert entry["last_run"]["language"] == "java"


def test_github_status_when_every_language_agrees(db_session):
    cfg = _cfg(languages="python,go")
    _run(db_session, 1, "github", 1.1, "error", language="python")
    _run(db_session, 2, "github", 1.0, "error", language="go")
    assert _by_source(get_sources_status(db_session, now=NOW, cfg=cfg))["github"]["status"] == "error"


def test_other_sources_have_no_language_breakdown(db_session):
    _run(db_session, 1, "signals:github", 1, "success")
    entries = _by_source(get_sources_status(db_session, now=NOW, cfg=_cfg()))
    assert entries["signals:github"]["languages"] is None
    assert entries["github"]["languages"] is None  # never ran


def test_aggregate_status():
    from core.collector_status import aggregate_status

    assert aggregate_status([]) == "never_run"
    assert aggregate_status(["success", "success"]) == "success"
    assert aggregate_status(["success", "error"]) == "partial"
    assert aggregate_status(["partial", "error"]) == "partial"
    assert aggregate_status(["error", "skipped"]) == "error"
    assert aggregate_status(["success", "running"]) == "running"
