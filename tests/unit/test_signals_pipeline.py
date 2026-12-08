from datetime import date, datetime, timezone
from unittest.mock import MagicMock, patch

from collector.signals import pipeline
from collector.signals.base import Signal, SignalSource, SignalType, SourceError

NOW = datetime(2026, 11, 20, tzinfo=timezone.utc)


def _signal(url="https://x/1", tags=("python",), metric=1, source="github", topic="python"):
    return Signal(
        source=source, type=SignalType.TREND, title="t", url=url,
        tags=tags, metric=metric, published_at=NOW, topic=topic,
    )


class _FakeSource(SignalSource):
    signal_type = SignalType.TREND

    def __init__(self, name, signals=None, error=None):
        self.name = name
        self._signals = signals or []
        self._error = error

    def fetch_topic(self, topic, limit):  # unused: fetch() is overridden
        raise NotImplementedError

    def fetch(self, topics, limit_per_topic):
        if self._error:
            raise self._error
        return self._signals


def test_merge_signals_unites_tags_and_keeps_best_metric():
    merged = pipeline.merge_signals(
        [
            _signal(tags=("python", "cli"), metric=10),
            _signal(tags=("go", "cli"), metric=50),
            _signal(url="https://x/2"),
        ]
    )
    assert len(merged) == 2
    first = next(s for s in merged if s.url == "https://x/1")
    assert first.tags == ("python", "cli", "go")
    assert first.metric == 50


def test_same_url_from_different_sources_is_not_merged():
    merged = pipeline.merge_signals([_signal(source="github"), _signal(source="reddit")])
    assert len(merged) == 2


def test_collect_signals_isolates_source_errors():
    ok = _FakeSource("ok", signals=[_signal(url="https://x/1"), _signal(url="https://x/2")])
    bad = _FakeSource("bad", error=SourceError("down"))
    fake_store = lambda db, raw: {"fetched": len(raw), "stored": len(raw), "snapshots": len(raw)}  # noqa: E731
    with patch.object(pipeline, "SessionLocal", return_value=MagicMock()), patch.object(
        pipeline, "store_signals", side_effect=fake_store
    ):
        results = pipeline.collect_signals(sources=[ok, bad], topics=["python"], limit_per_topic=5)

    assert results[0] == {
        "source": "ok", "type": "trend", "fetched": 2, "stored": 2, "snapshots": 2,
    }
    assert results[1]["source"] == "bad" and "down" in results[1]["error"]


def test_merge_keeps_first_topic():
    merged = pipeline.merge_signals([_signal(topic="python"), _signal(topic="go")])
    assert len(merged) == 1 and merged[0].topic == "python"


def test_same_item_under_two_topics_yields_two_snapshots():
    raw = [_signal(topic="python", metric=10), _signal(topic="go", metric=10)]
    ids = {("github", "https://x/1"): 7}
    rows = pipeline.build_snapshot_rows(raw, ids, date(2026, 11, 20))
    assert sorted((r["signal_id"], r["topic"]) for r in rows) == [(7, "go"), (7, "python")]
    assert all(r["snapshot_date"] == date(2026, 11, 20) and r["metric"] == 10 for r in rows)


def test_snapshots_skip_signals_without_topic_or_id():
    raw = [_signal(topic=""), _signal(url="https://x/2", topic="python")]
    ids = {("github", "https://x/1"): 1}  # https://x/2 was not stored (e.g. oversized URL)
    assert pipeline.build_snapshot_rows(raw, ids, date(2026, 11, 20)) == []


def test_store_signals_writes_registry_and_snapshots():
    raw = [_signal(topic="python"), _signal(topic="go")]
    db = MagicMock()
    with patch.object(pipeline, "_upsert_signals", return_value={("github", "https://x/1"): 3}), patch.object(
        pipeline, "_upsert_snapshots", side_effect=lambda d, rows: len(rows)
    ) as snapshots:
        result = pipeline.store_signals(db, raw)

    assert result == {"fetched": 1, "stored": 1, "snapshots": 2}
    assert len(snapshots.call_args.args[1]) == 2


def test_collect_signals_reports_skipped_sources_from_registry():
    skipped = [{"source": "reddit", "type": "pain", "skipped": "not configured"}]
    with patch.object(pipeline, "build_enabled_sources", return_value=([], skipped)):
        assert pipeline.collect_signals(topics=["python"]) == skipped


def test_each_source_gets_its_own_run_record(isolated_run_tracker):
    from sqlalchemy import select

    from db.models import CollectorRun

    ok = _FakeSource("ok", signals=[_signal(url="https://x/1")])
    bad = _FakeSource("bad", error=SourceError("down"))
    skipped = [{"source": "reddit", "type": "pain", "skipped": "not configured"}]
    fake_store = lambda db, raw: {"fetched": len(raw), "stored": len(raw), "snapshots": len(raw)}  # noqa: E731

    with patch.object(pipeline, "SessionLocal", return_value=MagicMock()), patch.object(
        pipeline, "store_signals", side_effect=fake_store
    ), patch.object(pipeline, "build_enabled_sources", return_value=([ok, bad], skipped)):
        pipeline.collect_signals(topics=["python"])

    db = isolated_run_tracker()
    runs = {r.source: r for r in db.scalars(select(CollectorRun)).all()}
    assert set(runs) == {"signals:ok", "signals:bad", "signals:reddit"}
    assert (runs["signals:ok"].status, runs["signals:ok"].items_collected) == ("success", 1)
    assert runs["signals:bad"].status == "error" and "down" in runs["signals:bad"].error_message
    assert runs["signals:reddit"].status == "skipped"


class _TopicSource(SignalSource):
    """Uses the real fetch(): fails for the topics in `failing`."""

    name = "topics"
    signal_type = SignalType.PAIN

    def __init__(self, failing):
        self._failing = set(failing)

    def fetch_topic(self, topic, limit):
        if topic in self._failing:
            raise RuntimeError("403 secondary rate limit")
        return [_signal(url=f"https://x/{topic}", source=self.name, topic=topic)]


def test_fetch_keeps_the_topics_that_failed():
    source = _TopicSource(failing={"go"})
    signals = source.fetch(["python", "go", "rust"], 5)
    assert [s.topic for s in signals] == ["python", "rust"]
    assert source.last_failures == ["go: 403 secondary rate limit"]

    source.fetch(["python"], 5)  # a later run starts clean
    assert source.last_failures == []


def _collect_with_runs(source, topics, isolated_run_tracker):
    from sqlalchemy import select

    from db.models import CollectorRun

    fake_store = lambda db, raw: {"fetched": len(raw), "stored": len(raw), "snapshots": len(raw)}  # noqa: E731
    with patch.object(pipeline, "SessionLocal", return_value=MagicMock()), patch.object(
        pipeline, "store_signals", side_effect=fake_store
    ):
        [result] = pipeline.collect_signals(sources=[source], topics=topics)
    [run] = isolated_run_tracker().scalars(select(CollectorRun)).all()
    return result, run


def test_some_topics_failing_makes_the_run_partial(isolated_run_tracker):
    """Production case: github_issues lost go and rust but the run said success."""
    result, run = _collect_with_runs(
        _TopicSource(failing={"go", "rust"}), ["python", "go", "rust"], isolated_run_tracker
    )
    assert result["stored"] == 1 and result["failed_topics"] == [
        "go: 403 secondary rate limit", "rust: 403 secondary rate limit",
    ]
    assert (run.status, run.items_collected) == ("partial", 1)
    assert run.error_message == "2 of 3 topics failed: go: 403 secondary rate limit"


def test_every_topic_failing_is_still_an_error(isolated_run_tracker):
    result, run = _collect_with_runs(
        _TopicSource(failing={"python", "go"}), ["python", "go"], isolated_run_tracker
    )
    assert "error" in result and "failed_topics" not in result
    assert run.status == "error"


def test_no_failures_is_a_plain_success(isolated_run_tracker):
    result, run = _collect_with_runs(_TopicSource(failing=()), ["python"], isolated_run_tracker)
    assert "failed_topics" not in result and run.status == "success"
