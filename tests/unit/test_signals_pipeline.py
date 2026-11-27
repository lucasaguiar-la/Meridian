from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from collector.signals import pipeline
from collector.signals.base import Signal, SignalSource, SignalType, SourceError

NOW = datetime(2026, 11, 20, tzinfo=timezone.utc)


def _signal(url="https://x/1", tags=("python",), metric=1, source="github"):
    return Signal(
        source=source, type=SignalType.TREND, title="t", url=url,
        tags=tags, metric=metric, published_at=NOW,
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
    with patch.object(pipeline, "SessionLocal", return_value=MagicMock()), patch.object(
        pipeline, "_upsert_signals", side_effect=lambda db, sigs: len(sigs)
    ):
        results = pipeline.collect_signals(sources=[ok, bad], topics=["python"], limit_per_topic=5)

    assert results[0] == {"source": "ok", "type": "trend", "fetched": 2, "stored": 2}
    assert results[1]["source"] == "bad" and "down" in results[1]["error"]


def test_collect_signals_reports_skipped_sources_from_registry():
    skipped = [{"source": "reddit", "type": "pain", "skipped": "not configured"}]
    with patch.object(pipeline, "build_enabled_sources", return_value=([], skipped)):
        assert pipeline.collect_signals(topics=["python"]) == skipped
