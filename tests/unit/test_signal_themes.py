from datetime import datetime, timedelta, timezone

import pytest

from api.routers.signals import list_signals, trending_topics
from collector.signals import pipeline
from collector.signals.base import Signal, SignalType
from collector.signals.themes import (
    GENERIC_THEMES,
    KNOWN_LANGUAGE_TAGS,
    SYNONYMS,
    extract_themes,
    theme_categories,
)
from db.models import SignalRecord, SignalSnapshot

NOW = datetime(2026, 11, 20, tzinfo=timezone.utc)


def test_language_names_are_not_themes():
    tags = ["python", "fastapi", "golang", "cpp", "csharp", "c++", "web"]
    assert extract_themes(tags, languages=[]) == ("fastapi", "web")


def test_themes_are_lowercased_stripped_and_unique():
    assert extract_themes([" LLM ", "llm", "", "Docker"], languages=[]) == ("llm", "docker")


def test_configured_languages_beyond_the_known_ones_are_dropped():
    assert extract_themes(["gleam", "wisp"], languages=["gleam"]) == ("wisp",)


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


# --- normalization ----------------------------------------------------------------

@pytest.mark.parametrize(
    "tags, expected",
    [
        (["llm", "LLMs", "large-language-models"], ("llm",)),
        (["k8s", "kubernetes"], ("kubernetes",)),
        (["Machine Learning", "machinelearning", "ML"], ("machine-learning",)),
        (["ai-agents", "ai-agent", "agents", "agentic-ai"], ("ai-agents",)),
        (["mcp", "mcp-server", "Model_Context_Protocol"], ("mcp",)),
        (["coding-agent", "coding-agents"], ("coding-agents",)),
    ],
)
def test_synonyms_become_one_theme(tags, expected):
    assert extract_themes(tags, languages=[]) == expected


def test_generic_tags_are_not_themes():
    tags = ["webdev", "Beginners", "open-source", "opensource", "showdev", "fastapi"]
    assert extract_themes(tags, languages=[]) == ("fastapi",)


def test_languages_that_are_not_searched_are_still_languages():
    assert extract_themes(["php", "css", "laravel", "html", "python3"], languages=[]) == ("laravel",)


@pytest.mark.parametrize("tag", ["python-3.15", "Python_3.12", "java-21", "go-1.23", "c-17"])
def test_a_language_version_is_the_language_axis(tag):
    assert extract_themes([tag, "asyncio"], languages=[]) == ("asyncio",)


def test_a_tag_that_starts_with_a_language_but_is_not_a_version_stays():
    assert extract_themes(["python-import", "rust-analyzer", "go-zero"], languages=[]) == (
        "python-import", "rust-analyzer", "go-zero",
    )


def test_a_synonym_of_a_generic_tag_is_dropped_too():
    assert extract_themes(["opensource", "oss"], languages=[]) == ()


def test_the_vocabularies_do_not_contradict_each_other():
    canonical = set(SYNONYMS.values())
    assert not canonical & GENERIC_THEMES  # a canonical theme must survive the filter
    assert not canonical & KNOWN_LANGUAGE_TAGS
    assert not set(SYNONYMS) & KNOWN_LANGUAGE_TAGS  # a variant would be dropped before mapping
    assert not set(SYNONYMS) & canonical  # one hop only: normalizing twice changes nothing
    for theme in canonical:
        assert extract_themes([theme], languages=[]) == (theme,)


# --- trending by theme ------------------------------------------------------------

def _seed(db, first_id, source, language, themes, metrics, *, earlier=False, age_days=1, title=None):
    today = datetime.now(timezone.utc).date()
    now = datetime.now(timezone.utc)
    for i, metric in enumerate(metrics):
        sid = first_id + i
        db.add(SignalRecord(
            id=sid, source=source, signal_type="trend", title=title or f"{source}-{language}-{sid}",
            url=f"https://{source}/{language}/{sid}", tags=[language, *themes], themes=themes,
            metric=metric, metric_label="m", published_at=now - timedelta(days=age_days)))
        db.add(SignalSnapshot(id=sid, signal_id=sid, topic=language, snapshot_date=today,
                              metric=metric))
        if earlier:  # GitHub is ranked by growth speed: it needs a second day
            db.add(SignalSnapshot(id=10_000 + sid, signal_id=sid, topic=language,
                                  snapshot_date=today - timedelta(days=2), metric=metric - 5))
    db.commit()


def _trending(db, language=None, trending_only=False, category=None):
    return trending_topics(
        window_days=7, limit=20, trending_only=trending_only, signal_type=None,
        language=language, category=category, db=db,
    )


def test_trending_groups_signals_by_theme_across_languages(db_session):
    # `llm` is backed by a Python repository set and a Go article set: two sources, two languages.
    _seed(db_session, 1, "github", "python", ["llm"], [90, 80, 70, 60, 50], earlier=True)
    _seed(db_session, 100, "devto", "go", ["llm"], [90, 80, 70, 60, 50])
    _seed(db_session, 200, "devto", "go", ["fastapi"], [9, 8, 7, 6, 5])

    out = _trending(db_session)
    by_theme = {t.theme: t for t in out.data}
    assert set(by_theme) == {"llm", "fastapi"}
    assert by_theme["llm"].languages == ["go", "python"]
    assert by_theme["llm"].source_count == 2 and by_theme["llm"].trending
    assert by_theme["fastapi"].languages == ["go"]
    assert [t.theme for t in _trending(db_session, trending_only=True).data] == ["llm"]


def test_one_signal_counts_once_per_theme_and_once_across_languages(db_session):
    _seed(db_session, 1, "devto", "python", ["llm", "agents"], [50, 40, 30, 20, 10])
    # The same article found again under another language.
    db_session.add(SignalSnapshot(
        id=900, signal_id=1, topic="go", snapshot_date=datetime.now(timezone.utc).date(), metric=50))
    db_session.commit()

    out = _trending(db_session)
    llm = next(t for t in out.data if t.theme == "llm")
    assert llm.sources[0].signal_count == 5  # not 6
    assert llm.languages == ["python", "go"]  # python has 5 of its signals, go 1
    assert {t.theme for t in out.data} == {"llm", "agents"}


def test_language_filter_keeps_only_that_languages_signals(db_session):
    _seed(db_session, 1, "devto", "python", ["llm"], [50, 40, 30, 20, 10])
    _seed(db_session, 100, "devto", "go", ["fastapi"], [50, 40, 30, 20, 10])

    out = _trending(db_session, language=" Python ")
    assert out.language == "python"
    assert [t.theme for t in out.data] == ["llm"]
    assert _trending(db_session, language="rust").data == []


def test_signals_without_themes_stay_out_of_the_theme_ranking(db_session):
    _seed(db_session, 1, "hackernews", "python", [], [50, 40, 30, 20, 10])
    out = _trending(db_session)
    assert out.data == [] and out.sources_scored == []


# --- categories -------------------------------------------------------------------

def test_categories_are_read_in_the_spelling_of_themes():
    assert theme_categories("AI, k8s, Machine Learning, ai, ") == (
        "ai", "kubernetes", "machine-learning",
    )
    assert theme_categories("") == ()


def test_default_categories_are_themes_that_survive_normalization():
    for category in theme_categories():
        assert extract_themes([category], languages=[]) == (category,)


def test_categories_are_not_ranked_but_offered_as_filters(db_session):
    _seed(db_session, 1, "devto", "python", ["ai", "llm"], [50, 40, 30, 20, 10])
    _seed(db_session, 100, "devto", "go", ["devops", "kubernetes"], [50, 40, 30, 20, 10])
    _seed(db_session, 200, "devto", "go", ["devops"], [5, 4, 3, 2, 1])  # only a category

    out = _trending(db_session)
    assert {t.theme for t in out.data} == {"llm", "kubernetes"}
    assert [(c.theme, c.signal_count) for c in out.categories] == [("devops", 10), ("ai", 5)]
    assert out.category is None


def test_category_filter_ranks_the_themes_of_its_signals(db_session):
    _seed(db_session, 1, "devto", "python", ["ai", "llm"], [50, 40, 30, 20, 10])
    _seed(db_session, 100, "devto", "go", ["devops", "kubernetes"], [50, 40, 30, 20, 10])

    out = _trending(db_session, category=" AI ")
    assert out.category == "ai"
    assert [t.theme for t in out.data] == ["llm"]  # the category itself is not a result
    assert [(c.theme, c.signal_count) for c in out.categories] == [("ai", 5), ("devops", 5)]  # tie: by name
    assert _trending(db_session, category="ai", language="go").data == []


def test_category_counts_follow_the_language_filter(db_session):
    _seed(db_session, 1, "devto", "python", ["ai", "llm"], [50, 40, 30, 20, 10])
    _seed(db_session, 100, "devto", "go", ["ai", "cli-tools"], [50, 40])
    out = _trending(db_session, language="go")
    assert [(c.theme, c.signal_count) for c in out.categories] == [("ai", 2)]


def test_configured_categories_replace_the_default(db_session, monkeypatch):
    from config.settings import settings

    monkeypatch.setattr(settings, "signals_theme_categories", "llm")
    _seed(db_session, 1, "devto", "python", ["ai", "llm"], [50, 40, 30, 20, 10])
    out = _trending(db_session)
    assert [t.theme for t in out.data] == ["ai"]
    assert [c.theme for c in out.categories] == ["llm"]


# --- the two-sources rule applies to the theme --------------------------------------

def _llm(out):
    return next(t for t in out.data if t.theme == "llm")


def test_llm_in_a_python_repository_and_a_go_article_is_trending(db_session):
    """The point of the theme axis: two sources agree on a theme in different languages."""
    _seed(db_session, 1, "github", "python", ["llm"], [90, 80, 70, 60, 50], earlier=True)
    _seed(db_session, 100, "devto", "go", ["llm"], [90, 80, 70, 60, 50])

    llm = _llm(_trending(db_session))
    assert llm.trending and llm.source_count == 2
    assert {s.source for s in llm.sources if s.corroborates} == {"github", "devto"}
    assert llm.languages == ["go", "python"]


def test_a_language_alone_is_not_trending_when_its_themes_differ(db_session):
    # Both sources are full of Python, but they talk about different things.
    _seed(db_session, 1, "github", "python", ["fastapi"], [90, 80, 70, 60, 50], earlier=True)
    _seed(db_session, 100, "devto", "python", ["pandas"], [90, 80, 70, 60, 50])

    out = _trending(db_session)
    assert {t.theme for t in out.data} == {"fastapi", "pandas"}
    assert not any(t.trending for t in out.data)
    assert _trending(db_session, trending_only=True).data == []


def test_one_source_under_two_languages_is_still_one_source(db_session):
    _seed(db_session, 1, "devto", "python", ["llm"], [90, 80, 70, 60, 50])
    _seed(db_session, 100, "devto", "go", ["llm"], [90, 80, 70, 60, 50])

    llm = _llm(_trending(db_session))
    assert llm.source_count == 1 and not llm.trending


def test_with_a_language_filter_the_sources_must_agree_inside_it(db_session):
    _seed(db_session, 1, "github", "python", ["llm"], [90, 80, 70, 60, 50], earlier=True)
    _seed(db_session, 100, "devto", "go", ["llm"], [90, 80, 70, 60, 50])
    # A second pair, both in Python.
    _seed(db_session, 200, "devto", "python", ["rag"], [90, 80, 70, 60, 50])
    _seed(db_session, 300, "github", "python", ["rag"], [90, 80, 70, 60, 50], earlier=True)

    python = _trending(db_session, language="python")
    assert {t.theme: t.trending for t in python.data} == {"llm": False, "rag": True}
    assert _llm(python).source_count == 1


def test_a_source_below_the_percentile_floor_does_not_corroborate(db_session):
    _seed(db_session, 1, "github", "python", ["llm"], [90, 80, 70, 60, 50], earlier=True)
    # dev.to has an `llm` article, but it is the least reacted-to of its five.
    _seed(db_session, 100, "devto", "python", ["fastapi"], [50, 40, 30, 20])
    _seed(db_session, 150, "devto", "python", ["llm"], [1])

    llm = _llm(_trending(db_session))
    devto = next(s for s in llm.sources if s.source == "devto")
    assert not devto.corroborates and devto.top_signal.percentile < 50
    assert llm.source_count == 1 and not llm.trending


def test_a_stale_signal_does_not_corroborate(db_session):
    _seed(db_session, 1, "github", "python", ["llm"], [90, 80, 70, 60, 50], earlier=True)
    _seed(db_session, 100, "devto", "python", ["llm"], [90, 80, 70, 60, 50], age_days=60)

    llm = _llm(_trending(db_session))
    assert llm.source_count == 1 and not llm.trending


def test_the_minimum_number_of_sources_is_configurable(db_session, monkeypatch):
    from config.settings import settings

    _seed(db_session, 1, "github", "python", ["llm"], [90, 80, 70, 60, 50], earlier=True)
    _seed(db_session, 100, "devto", "go", ["llm"], [90, 80, 70, 60, 50])
    assert _llm(_trending(db_session)).trending
    monkeypatch.setattr(settings, "signals_trending_min_sources", 3)
    assert not _llm(_trending(db_session)).trending


def test_sources_without_themes_are_listed_with_the_reason(db_session, monkeypatch):
    from config.settings import settings

    monkeypatch.setattr(settings, "signals_reddit_enabled", True)
    _seed(db_session, 1, "github", "python", ["llm"], [90, 80, 70, 60, 50], earlier=True)
    _seed(db_session, 100, "reddit", "python", [], [90, 80, 70, 60, 50])

    out = _trending(db_session)
    [reddit] = out.sources_without_themes  # Hacker News has themes now: it is not listed
    assert reddit.source == "reddit" and reddit.signal_count == 5
    assert "not a theme" in reddit.reason
    assert "reddit" not in out.sources_scored


def test_a_source_that_is_off_and_has_no_data_is_not_listed(db_session):
    assert _trending(db_session).sources_without_themes == []  # Reddit is off by default


def test_an_enabled_source_without_themes_is_listed_even_with_no_data(db_session, monkeypatch):
    from config.settings import settings

    monkeypatch.setattr(settings, "signals_reddit_enabled", True)
    [reddit] = _trending(db_session).sources_without_themes
    assert (reddit.source, reddit.signal_count) == ("reddit", 0)


def test_a_disabled_source_with_data_is_still_listed(db_session):
    _seed(db_session, 100, "reddit", "python", [], [90, 80])
    [reddit] = _trending(db_session).sources_without_themes
    assert (reddit.source, reddit.signal_count) == ("reddit", 2)


def test_hacker_news_can_back_a_theme_through_its_title_themes(db_session):
    _seed(db_session, 1, "devto", "python", ["llm"], [90, 80, 70, 60, 50])
    _seed(db_session, 100, "hackernews", "rust", ["llm"], [90, 80, 70, 60, 50])

    out = _trending(db_session)
    llm = _llm(out)
    assert llm.trending and {s.source for s in llm.sources} == {"devto", "hackernews"}
    assert llm.languages == ["python", "rust"]
    assert out.sources_without_themes == []  # Reddit is off and empty


# --- the same story posted again ----------------------------------------------------

def _laravel_reposts(db):
    """Five Hacker News stories about `llm`, and four copies of one about `laravel`."""
    _seed(db, 1, "devto", "python", ["laravel", "llm"], [90, 80, 70, 60, 50])
    _seed(db, 100, "hackernews", "rust", ["llm"], [90, 80, 70, 60, 50])
    _seed(db, 200, "hackernews", "rust", ["laravel"], [100, 90, 80, 70], title="Laravel Rust")
    _seed(db, 300, "hackernews", "php", ["laravel"], [5], title="Show HN: Laravel Rust")


def _source(out, theme, source):
    topic = next(t for t in out.data if t.theme == theme)
    return next(s for s in topic.sources if s.source == source)


def test_reposts_of_one_story_count_as_one_signal(db_session):
    _laravel_reposts(db_session)

    hn = _source(_trending(db_session), "laravel", "hackernews")
    assert hn.signal_count == 1 and hn.top_signal.metric == 100  # the best of the five copies


def test_deduplication_can_be_turned_off(db_session, monkeypatch):
    from config.settings import settings

    monkeypatch.setattr(settings, "signals_title_dedup_similarity", 0)
    _laravel_reposts(db_session)

    assert _source(_trending(db_session), "laravel", "hackernews").signal_count == 5


def test_the_same_title_in_two_sources_is_not_merged(db_session):
    _seed(db_session, 1, "devto", "python", ["llm"], [90, 80, 70, 60, 50])
    _seed(db_session, 10, "devto", "python", ["llm"], [95], title="Laravel Rust")
    _seed(db_session, 100, "hackernews", "rust", ["llm"], [90, 80, 70, 60, 50])
    _seed(db_session, 200, "hackernews", "rust", ["llm"], [95], title="Laravel Rust")

    out = _trending(db_session)
    assert _source(out, "llm", "devto").signal_count == 6
    assert _source(out, "llm", "hackernews").signal_count == 6


def test_reposts_do_not_inflate_the_category_counts(db_session):
    _seed(db_session, 1, "hackernews", "rust", ["ai", "llm"], [100, 90, 80, 70, 60], title="Same story")
    _seed(db_session, 10, "hackernews", "rust", ["ai"], [5, 4, 3, 2, 1])
    out = _trending(db_session)
    assert [(c.theme, c.signal_count) for c in out.categories] == [("ai", 6)]  # not 10


def test_the_story_that_stays_carries_the_themes_of_its_repeats(db_session):
    # Two questions with one title, tagged differently: neither theme may lose its signal.
    _seed(db_session, 1, "stackoverflow", "python", ["metaclass"], [50], title="What is a metaclass")
    _seed(db_session, 2, "stackoverflow", "python", ["terminology"], [40], title="What is a metaclass?")
    _seed(db_session, 10, "stackoverflow", "python", ["pandas"], [30, 20, 10, 9], )

    out = _trending(db_session)
    assert {t.theme for t in out.data} == {"metaclass", "terminology", "pandas"}
    for theme in ("metaclass", "terminology"):
        so = _source(out, theme, "stackoverflow")
        assert so.signal_count == 1 and so.top_signal.metric == 50  # the same story, once
