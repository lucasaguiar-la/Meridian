from datetime import datetime, timedelta, timezone

from api.routers.signals import list_signals
from collector.signals import pipeline
from collector.signals.base import Signal, SignalType
from collector.signals.themes import extract_themes
from db.models import SignalRecord

NOW = datetime(2026, 11, 20, tzinfo=timezone.utc)


def test_language_names_are_not_themes():
    tags = ["python", "fastapi", "golang", "cpp", "csharp", "c++", "web"]
    assert extract_themes(tags, languages=[]) == ("fastapi", "web")


def test_themes_are_lowercased_stripped_and_unique():
    assert extract_themes([" LLM ", "llm", "", "Docker"], languages=[]) == ("llm", "docker")


def test_configured_languages_beyond_the_known_ones_are_dropped():
    assert extract_themes(["ruby", "rails"], languages=["ruby"]) == ("rails",)


def test_default_languages_come_from_the_settings(monkeypatch):
    from config.settings import settings

    monkeypatch.setattr(settings, "languages", "python,elixir")
    assert extract_themes(["elixir", "phoenix"]) == ("phoenix",)


def _signal(themes, url="https://x/1"):
    return Signal(
        source="github", type=SignalType.TREND, title="t", url=url, tags=("python",),
        themes=themes, metric=1, published_at=NOW, topic="python",
    )


def test_merge_unites_themes():
    [merged] = pipeline.merge_signals([_signal(("cli", "llm")), _signal(("llm", "agents"))])
    assert merged.themes == ("cli", "llm", "agents")


def test_list_filters_by_theme_not_by_tag(db_session):
    rows = [
        (1, ["python", "llm"], ["llm"]),
        (2, ["python", "cli"], ["cli"]),
        (3, ["llm"], []),  # the word is a tag, but not one of the item's themes
    ]
    for sid, tags, themes in rows:
        db_session.add(
            SignalRecord(
                id=sid, source="github", signal_type="trend", title=f"s{sid}",
                url=f"https://x/{sid}", tags=tags, themes=themes, metric=1,
                metric_label="stars", published_at=NOW - timedelta(days=sid),
            )
        )
    db_session.commit()

    out = list_signals(
        source=None, signal_type=None, tag=None, theme="LLM", limit=50, offset=0, db=db_session
    )
    assert [s.title for s in out.data] == ["s1"]
    assert out.data[0].themes == ["llm"]
