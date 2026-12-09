from datetime import date, datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest
from sqlalchemy.dialects import postgresql

from api.routers.signals import rising_signals, trending_topics
from collector.signals import pipeline
from collector.signals.base import Signal, SignalType
from core.signal_scoring import (
    ScoringConfig,
    SignalPoint,
    decay_weight,
    percentile_ranks,
    score_topics,
)
from db.models import SignalRecord, SignalSnapshot

NOW = datetime(2026, 11, 25, 12, tzinfo=timezone.utc)
CFG = ScoringConfig(half_life_days=7, min_sources=2, min_percentile=50, top_n=2, min_sample=3)


def _points(source, topic, metrics, age_days=0, start_id=0, label="m"):
    """One signal per metric, all under `topic`, published `age_days` ago."""
    return [
        SignalPoint(
            signal_id=start_id + i,
            source=source,
            signal_type="trend",
            topic=topic,
            title=f"{source}-{topic}-{i}",
            url=f"https://{source}/{topic}/{i}",
            metric=m,
            metric_label=label,
            published_at=NOW - timedelta(days=age_days),
        )
        for i, m in enumerate(metrics)
    ]


def _topic(result, name):
    return next(t for t in result["topics"] if t["topic"] == name)


# --- percentile -------------------------------------------------------------

def test_percentile_orders_values_and_handles_ties():
    assert percentile_ranks([10, 20, 30, 40]) == [12.5, 37.5, 62.5, 87.5]
    assert percentile_ranks([5, 5]) == [50.0, 50.0]
    assert percentile_ranks([7]) == [50.0]
    assert percentile_ranks([]) == []


def test_different_scales_with_same_relative_rank_score_the_same():
    stars = _points("github", "python", [100_000, 50_000, 10_000], start_id=0)
    votes = _points("stackoverflow", "python", [50, 25, 5], start_id=100)
    result = score_topics(stars + votes, NOW, CFG)
    by_source = {s["source"]: s for s in _topic(result, "python")["sources"]}
    assert by_source["github"]["score"] == by_source["stackoverflow"]["score"]
    assert by_source["github"]["top_signal"]["percentile"] == by_source["stackoverflow"]["top_signal"]["percentile"]


def test_percentile_is_computed_across_topics_of_the_same_source():
    # python holds the big numbers, go the small ones: go must rank below python.
    pts = _points("github", "python", [1000, 900, 800]) + _points("github", "go", [3, 2, 1], start_id=10)
    result = score_topics(pts, NOW, CFG)
    assert _topic(result, "python")["score"] > _topic(result, "go")["score"]


def test_source_with_too_few_signals_is_skipped():
    pts = _points("github", "python", [5, 4, 3]) + _points("reddit", "python", [9], start_id=50)
    result = score_topics(pts, NOW, CFG)
    assert result["sources_scored"] == ["github"]
    assert result["sources_skipped"][0]["source"] == "reddit"
    assert result["sources_skipped"][0]["reason"] == "insufficient data"


# --- decay ------------------------------------------------------------------

def test_decay_weight_halves_each_half_life():
    assert decay_weight(NOW, NOW, 7) == 1.0
    assert decay_weight(NOW - timedelta(days=7), NOW, 7) == pytest.approx(0.5)
    assert decay_weight(NOW - timedelta(days=14), NOW, 7) == pytest.approx(0.25)
    assert decay_weight(NOW + timedelta(days=3), NOW, 7) == 1.0  # future date = age 0


def test_decay_weight_accepts_naive_datetimes_from_sqlite():
    naive = (NOW - timedelta(days=7)).replace(tzinfo=None)
    assert decay_weight(naive, NOW, 7) == pytest.approx(0.5)


def test_older_signals_lower_the_topic_score():
    fresh = _points("github", "python", [30, 20, 10], age_days=0)
    old = _points("github", "python", [30, 20, 10], age_days=14)
    assert (
        score_topics(old, NOW, CFG)["topics"][0]["score"]
        < score_topics(fresh, NOW, CFG)["topics"][0]["score"]
    )


# --- trending rule ----------------------------------------------------------

def test_topic_in_a_single_source_is_not_trending():
    result = score_topics(_points("github", "python", [30, 20, 10]), NOW, CFG)
    topic = _topic(result, "python")
    assert topic["trending"] is False and topic["source_count"] == 1


def test_topic_backed_by_two_sources_is_trending():
    pts = _points("github", "python", [30, 20, 10]) + _points("stackoverflow", "python", [9, 8, 7], start_id=10)
    topic = _topic(score_topics(pts, NOW, CFG), "python")
    assert topic["trending"] is True and topic["source_count"] == 2


def test_two_sources_but_one_below_the_median_does_not_count():
    # In stackoverflow, python only has the weakest signal (bottom percentile).
    so = _points("stackoverflow", "go", [100, 90, 80], start_id=10) + _points(
        "stackoverflow", "python", [1], start_id=20
    )
    pts = _points("github", "python", [30, 20, 10]) + so
    topic = _topic(score_topics(pts, NOW, CFG), "python")
    by_source = {s["source"]: s for s in topic["sources"]}
    assert by_source["stackoverflow"]["corroborates"] is False
    assert topic["trending"] is False


def test_very_old_signal_does_not_corroborate():
    pts = _points("github", "python", [30, 20, 10]) + _points(
        "stackoverflow", "python", [9, 8, 7], age_days=30, start_id=10
    )
    topic = _topic(score_topics(pts, NOW, CFG), "python")
    assert topic["trending"] is False


def test_topics_are_ranked_by_score_and_backing_sources_help():
    pts = (
        _points("github", "python", [30, 20, 10])
        + _points("stackoverflow", "python", [9, 8, 7], start_id=10)
        + _points("github", "go", [30, 20, 10], start_id=20)
    )
    result = score_topics(pts, NOW, CFG)
    assert [t["topic"] for t in result["topics"]][0] == "python"


def test_no_points_gives_empty_result():
    assert score_topics([], NOW, CFG) == {
        "sources_scored": [], "sources_skipped": [], "topics": []
    }


# --- endpoint ---------------------------------------------------------------

def _seed(db, source, topic, first_id, metrics, snapshot_date, published_at, earlier=None,
          theme=None):
    """Seed signals (searched under language `topic`, themed `theme`) with a snapshot on `snapshot_date`.

    `earlier` = (date, metrics) adds an older snapshot per signal, which GitHub
    (a cumulative metric) needs to have a growth speed.
    """
    for i, metric in enumerate(metrics):
        sid = first_id + i
        db.add(
            SignalRecord(
                id=sid, source=source, signal_type="trend", title=f"{source}{sid}",
                url=f"https://{source}/{topic}/{i}", tags=[topic], themes=[theme or topic], metric=metric,
                metric_label="m", published_at=published_at,
            )
        )
        db.add(
            SignalSnapshot(
                id=sid, signal_id=sid, topic=topic, snapshot_date=snapshot_date, metric=metric
            )
        )
        if earlier:
            db.add(
                SignalSnapshot(
                    id=10_000 + sid, signal_id=sid, topic=topic,
                    snapshot_date=earlier[0], metric=earlier[1][i],
                )
            )
    db.commit()


def test_trending_endpoint_end_to_end(db_session):
    today = datetime.now(timezone.utc).date()
    published = datetime.now(timezone.utc) - timedelta(days=1)
    before = today - timedelta(days=2)
    # GitHub is ranked by stars gained per day, so it needs an earlier snapshot.
    _seed(db_session, "github", "python", 1, [300, 200, 100, 90, 80], today, published,
          earlier=(before, [200, 150, 90, 85, 78]))
    _seed(db_session, "stackoverflow", "python", 100, [30, 20, 10, 9, 8], today, published)
    _seed(db_session, "github", "go", 200, [5, 4, 3, 2, 1], today, published,
          earlier=(before, [5, 4, 3, 2, 1]))

    out = trending_topics(window_days=7, limit=20, trending_only=False, signal_type=None, language=None, category=None, db=db_session)
    assert out.sources_scored == ["github", "stackoverflow"]
    assert out.awaiting_history == []
    python = next(t for t in out.data if t.theme == "python")
    go = next(t for t in out.data if t.theme == "go")
    assert python.trending is True and python.source_count == 2
    assert go.trending is False

    only = trending_topics(window_days=7, limit=20, trending_only=True, signal_type=None, language=None, category=None, db=db_session)
    assert [t.theme for t in only.data] == ["python"]

    one = trending_topics(window_days=7, limit=1, trending_only=False, signal_type=None, language=None, category=None, db=db_session)
    assert len(one.data) == 1


def test_trending_endpoint_window_uses_snapshot_date_and_latest_snapshot(db_session):
    today = datetime.now(timezone.utc).date()
    published = datetime.now(timezone.utc)
    _seed(db_session, "stackoverflow", "python", 1, [5, 4, 3, 2, 1], today - timedelta(days=30), published)
    out = trending_topics(window_days=7, limit=20, trending_only=False, signal_type=None, language=None, category=None, db=db_session)
    assert out.data == [] and out.sources_scored == []

    # A newer snapshot of signal 1 inside the window supersedes the old metric.
    db_session.add(SignalSnapshot(id=900, signal_id=1, topic="python", snapshot_date=today, metric=999))
    db_session.commit()
    out = trending_topics(window_days=60, limit=20, trending_only=False, signal_type=None, language=None, category=None, db=db_session)
    top = out.data[0].sources[0].top_signal
    assert top.metric == 999 and top.velocity_per_day is None
    assert out.data[0].sources[0].basis == "metric"


def test_github_is_ranked_by_growth_speed_not_total_stars(db_session):
    today = datetime.now(timezone.utc).date()
    published = datetime.now(timezone.utc) - timedelta(days=1)
    before = today - timedelta(days=4)
    # 900 -> 904 (+1/day) vs 100 -> 140 (+10/day): the small repo is growing faster.
    _seed(db_session, "github", "python", 1, [904, 100 + 40, 50, 40, 30], today, published,
          earlier=(before, [900, 100, 50, 40, 30]))
    _seed(db_session, "stackoverflow", "python", 100, [30, 20, 10, 9, 8], today, published)

    out = trending_topics(window_days=7, limit=20, trending_only=False, signal_type=None, language=None, category=None, db=db_session)
    github = next(s for s in out.data[0].sources if s.source == "github")
    assert github.basis == "velocity"
    assert github.top_signal.velocity_per_day == 10.0  # (140 - 100) / 4 days
    assert github.top_signal.metric == 140 and github.top_signal.metric_label == "m"
    stack = next(s for s in out.data[0].sources if s.source == "stackoverflow")
    assert stack.basis == "metric" and stack.top_signal.velocity_per_day is None


def test_github_signals_without_two_snapshots_wait_for_history(db_session):
    today = datetime.now(timezone.utc).date()
    published = datetime.now(timezone.utc)
    _seed(db_session, "github", "python", 1, [5, 4, 3, 2, 1], today, published)  # one snapshot each
    _seed(db_session, "stackoverflow", "python", 100, [30, 20, 10, 9, 8], today, published)
    out = trending_topics(window_days=7, limit=20, trending_only=False, signal_type=None, language=None, category=None, db=db_session)
    assert [a.model_dump() for a in out.awaiting_history] == [{"source": "github", "signals": 5}]
    assert out.sources_scored == ["stackoverflow"]  # github has no speed yet


def test_rising_endpoint_orders_by_stars_per_day(db_session):
    today = datetime.now(timezone.utc).date()
    published = datetime.now(timezone.utc)
    before = today - timedelta(days=5)
    _seed(db_session, "github", "python", 1, [500, 300, 200], today, published,
          earlier=(before, [495, 200, 200]))  # +1/day, +20/day, flat
    _seed(db_session, "github", "go", 10, [90], today, published)  # only one snapshot
    _seed(db_session, "stackoverflow", "python", 100, [30], today, published,
          earlier=(before, [1]))  # not a cumulative metric: ignored

    out = rising_signals(topic=None, window_days=14, limit=20, db=db_session)
    assert [r.velocity_per_day for r in out.data] == [20.0, 1.0, 0.0]
    first = out.data[0]
    assert first.source == "github" and first.change == 100 and first.days_observed == 5
    assert first.metric == 300 and first.first_seen == before and first.last_seen == today
    assert out.awaiting_history == 1  # the go repository

    only_go = rising_signals(topic="GO ", window_days=14, limit=20, db=db_session)
    assert only_go.data == [] and only_go.awaiting_history == 1

    limited = rising_signals(topic="python", window_days=14, limit=1, db=db_session)
    assert len(limited.data) == 1 and limited.data[0].velocity_per_day == 20.0


def test_rising_endpoint_respects_the_window(db_session):
    today = datetime.now(timezone.utc).date()
    published = datetime.now(timezone.utc)
    _seed(db_session, "github", "python", 1, [100], today, published,
          earlier=(today - timedelta(days=20), [10]))
    inside = rising_signals(topic=None, window_days=30, limit=20, db=db_session)
    assert inside.data[0].velocity_per_day == 4.5  # (100 - 10) / 20 days
    outside = rising_signals(topic=None, window_days=7, limit=20, db=db_session)
    assert outside.data == [] and outside.awaiting_history == 1  # only the newest snapshot is in


# --- pipeline ---------------------------------------------------------------

def test_upsert_refreshes_published_at_for_moving_dates():
    signal = Signal(
        source="github", type=SignalType.TREND, title="t", url="https://x/1",
        tags=("python",), metric=1, published_at=NOW, topic="python",
    )
    db = MagicMock()
    pipeline._upsert_signals(db, [signal])
    stmt = db.execute.call_args[0][0]
    sql = str(stmt.compile(dialect=postgresql.dialect()))
    update_part = sql.split("DO UPDATE SET", 1)[1]
    assert "published_at = excluded.published_at" in update_part
