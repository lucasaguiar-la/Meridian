from datetime import date, datetime, timezone

from api.routers.signals import signal_growth
from core.signal_growth import week_start, weekly_growth
from db.models import SignalRecord, SignalSnapshot

# 2026-11-25 is a Wednesday; its ISO week starts on Monday 2026-11-23.
TODAY = date(2026, 11, 25)
W0 = date(2026, 11, 23)
W1 = date(2026, 11, 16)
W2 = date(2026, 11, 9)


def test_week_starts_on_monday():
    assert week_start(date(2026, 11, 25)) == date(2026, 11, 23)
    assert week_start(date(2026, 11, 23)) == date(2026, 11, 23)
    assert week_start(date(2026, 11, 29)) == date(2026, 11, 23)


def test_uses_last_snapshot_of_each_signal_in_the_week():
    rows = [
        (1, date(2026, 11, 16), 10),
        (1, date(2026, 11, 20), 30),  # last in week W1 for signal 1
        (2, date(2026, 11, 18), 5),
    ]
    points = weekly_growth(rows, weeks=2, today=TODAY)
    w1 = next(p for p in points if p["week_start"] == W1)
    assert w1["signal_count"] == 2 and w1["metric_total"] == 35


def test_change_percentage_against_previous_week():
    rows = [
        (1, date(2026, 11, 10), 100),
        (1, date(2026, 11, 17), 150),
        (1, date(2026, 11, 24), 90),
    ]
    points = weekly_growth(rows, weeks=3, today=TODAY)
    assert [p["week_start"] for p in points] == [W2, W1, W0]
    assert [p["metric_total"] for p in points] == [100, 150, 90]
    assert points[0]["metric_total_change_pct"] is None  # first week of the window
    assert points[1]["metric_total_change_pct"] == 50.0
    assert points[2]["metric_total_change_pct"] == -40.0


def test_empty_weeks_are_zero_and_change_from_zero_is_none():
    rows = [(1, date(2026, 11, 24), 40)]
    points = weekly_growth(rows, weeks=3, today=TODAY)
    assert [p["signal_count"] for p in points] == [0, 0, 1]
    assert points[2]["metric_total_change_pct"] is None
    assert points[2]["signal_count_change_pct"] is None


def test_current_week_is_flagged_partial_and_old_rows_are_ignored():
    rows = [(1, date(2026, 1, 5), 999), (1, date(2026, 11, 24), 1)]
    points = weekly_growth(rows, weeks=2, today=TODAY)
    assert [p["partial"] for p in points] == [False, True]
    assert sum(p["metric_total"] for p in points) == 1


def _add_signal(db, id, source, signal_type, label):
    db.add(
        SignalRecord(
            id=id, source=source, signal_type=signal_type, title=f"s{id}", url=f"u{id}",
            tags=[], metric=0, metric_label=label, published_at=datetime(2026, 11, 1, tzinfo=timezone.utc),
        )
    )


def _add_snapshot(db, id, signal_id, topic, day, metric):
    db.add(SignalSnapshot(id=id, signal_id=signal_id, topic=topic, snapshot_date=day, metric=metric))


def test_growth_endpoint_groups_by_source_and_filters_topic(db_session):
    from datetime import timedelta

    today = datetime.now(timezone.utc).date()
    last_week = today - timedelta(days=7)
    _add_signal(db_session, 1, "github", "trend", "stars")
    _add_signal(db_session, 2, "stackoverflow", "question", "score")
    db_session.commit()
    _add_snapshot(db_session, 1, 1, "python", last_week, 100)
    _add_snapshot(db_session, 2, 1, "python", today, 150)
    _add_snapshot(db_session, 3, 2, "python", today, 7)
    _add_snapshot(db_session, 4, 1, "rust", today, 999)  # other topic, must be ignored
    db_session.commit()

    result = signal_growth(topic=" Python ", source=None, signal_type=None, weeks=2, db=db_session)

    assert result.topic == "python"
    assert [s.source for s in result.series] == ["github", "stackoverflow"]
    github = result.series[0]
    assert github.type == "trend" and github.metric_label == "stars"
    assert [p.metric_total for p in github.points] == [100, 150]
    assert github.points[1].metric_total_change_pct == 50.0
    assert github.points[1].partial is True

    only_so = signal_growth(topic="python", source="stackoverflow", signal_type=None, weeks=2, db=db_session)
    assert [s.source for s in only_so.series] == ["stackoverflow"]
