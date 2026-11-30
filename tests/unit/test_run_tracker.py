from unittest.mock import patch

import pytest
from sqlalchemy import select

from collector import run_tracker
from db.models import CollectorRun


def _rows(factory):
    db = factory()
    try:
        return db.scalars(select(CollectorRun).order_by(CollectorRun.id)).all()
    finally:
        db.close()


def test_summarize_success_counts_items():
    results = [{"stored": 5}, {"stored": 3}, {"open_positions_count": 10}]
    assert run_tracker.summarize(results) == ("success", 9, None)


def test_summarize_partial_and_error():
    status, items, error = run_tracker.summarize([{"stored": 2}, {"error": "boom"}])
    assert (status, items) == ("partial", 2) and "1 of 2 failed: boom" == error

    status, items, error = run_tracker.summarize([{"error": "a"}, {"error": "b"}])
    assert (status, items) == ("error", 0) and "2 of 2 failed: a" == error


def test_summarize_skipped_and_empty():
    assert run_tracker.summarize([{"skipped": "not configured"}]) == (
        "skipped", 0, "not configured",
    )
    assert run_tracker.summarize([]) == ("success", 0, None)


def test_start_and_finish_run_record_one_row(isolated_run_tracker):
    run_id = run_tracker.start_run("signals:github")
    assert _rows(isolated_run_tracker)[0].status == "running"

    run_tracker.finish_run(run_id, "success", items=7)
    [row] = _rows(isolated_run_tracker)
    assert (row.source, row.status, row.items_collected) == ("signals:github", "success", 7)
    assert row.finished_at is not None and row.error_message is None


def test_track_source_records_partial_result(isolated_run_tracker):
    results = run_tracker.track_source("adzuna", lambda: [{"stored": 1}, {"error": "x"}])
    assert len(results) == 2
    [row] = _rows(isolated_run_tracker)
    assert (row.source, row.status, row.items_collected) == ("adzuna", "partial", 1)


def test_track_source_records_error_and_reraises(isolated_run_tracker):
    def boom():
        raise RuntimeError("down")

    with pytest.raises(RuntimeError):
        run_tracker.track_source("remoteok", boom)
    [row] = _rows(isolated_run_tracker)
    assert (row.status, row.error_message) == ("error", "down")


def test_record_skipped(isolated_run_tracker):
    run_tracker.record_skipped("adzuna", "Adzuna credentials not set")
    [row] = _rows(isolated_run_tracker)
    assert (row.source, row.status, row.error_message) == (
        "adzuna", "skipped", "Adzuna credentials not set",
    )


def test_tracking_failures_never_break_the_collection():
    with patch.object(run_tracker, "SessionLocal", side_effect=RuntimeError("db down")):
        assert run_tracker.start_run("github") is None
        run_tracker.finish_run(None, "success")  # no-op
        run_tracker.finish_run(5, "success")  # swallowed
        assert run_tracker.track_source("github", lambda: [{"stored": 1}]) == [{"stored": 1}]
        assert run_tracker.mark_interrupted_runs() == 0


def test_mark_interrupted_runs_closes_only_running(isolated_run_tracker):
    stuck = run_tracker.start_run("github", language="python")
    done = run_tracker.start_run("adzuna")
    run_tracker.finish_run(done, "success", items=1)

    assert run_tracker.mark_interrupted_runs() == 1
    rows = {r.id: r for r in _rows(isolated_run_tracker)}
    assert rows[stuck].status == "error"
    assert rows[stuck].error_message == "interrupted (collector restarted)"
    assert rows[stuck].finished_at is not None
    assert rows[done].status == "success"
