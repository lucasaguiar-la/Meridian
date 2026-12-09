from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest

from collector.signals.sources import HackerNewsSource
from collector.signals.sources.hackernews import _load_vocabulary as real_load_vocabulary
from collector.signals.theme_matching import ThemeMatcher
from collector.signals.themes import SYNONYMS, parse_theme_list
from db.models import SignalRecord
from db.signal_queries import theme_vocabulary

# What the other sources' themes look like in the stored data.
VOCABULARY = {
    "ai", "ai-agents", "coding-agents", "llm", "mcp", "rag", "claude", "claude-code", "codex",
    "react", "cursor", "windows", "laravel", "git", "linux", "database", "security",
    "self-hosted", "seo", "testing", "webassembly", "postgresql", "kubernetes", "nextjs",
    "nodejs", "machine-learning", "python-3.15", "python-import", "api", "bot", "web", "skills",
}
MATCHER = ThemeMatcher(VOCABULARY)


# Titles as Hacker News returned them for the language searches.
@pytest.mark.parametrize(
    "title, expected",
    [
        # `ReAct` is a prompting pattern, not the library; `LLMs` is the synonym of llm.
        ("A simple Python implementation of the ReAct pattern for LLMs", ("llm",)),
        ("NitroUI – Build native apps with React and TypeScript", ("react",)),
        # The longest term wins: not also `claude`.
        ("Show HN: Verre, a 14MB Rust UI for Claude Code, Codex, and ACP CLIs",
         ("claude-code", "codex")),
        # "AI agents" is one theme, not `ai` plus a loose word.
        ("A Python client to load tables and ask them questions with AI agents using MCP",
         ("ai-agents", "mcp")),
        ("Port your codebase to Rust with AI coding agents", ("coding-agents",)),
        # A hyphen after the term still ends the word.
        ("Show HN: Zmb-audit – Zero-dep Python AST auditor for AI-generated dead code", ("ai",)),
        # `web` is an everyday word: ignored, so only `laravel` is found.
        ("Laravel for Rust: a full-stack Rust web framework, inspired by PHP Laravel",
         ("laravel",)),
        ("Nvdriver is a clean-room, open-source Rust Linux kernel driver for Nvidia GPUs",
         ("linux",)),
        ("Show HN: Gitto. A desktop Git client in Rust, with repos over SSH", ("git",)),
        ("Show HN: RustPost – Self-hosted mail suite in a single Rust binary (AGPL)",
         ("self-hosted",)),
        ("Direct DOM Access from WebAssembly, with Zero JavaScript: A Servo Experiment",
         ("webassembly",)),
        ("From WITHIN – Local mutation testing for Python", ("testing",)),
        ("The PSF Security Roadmap for Python and PyPI", ("security",)),
        # A language version is the language axis: `python-3.15` is never matched.
        ("Python 3.15.3 and 3.14.11 Released with Fixes", ()),
        # Titles with no theme at all.
        ("JavaScript Turns 31", ()),
        ("Rust (game) is being rewritten in C#", ()),
        ("Python on the Back end is Dead", ()),
    ],
)
def test_real_hacker_news_titles(title, expected):
    assert MATCHER.match(title) == expected


@pytest.mark.parametrize(
    "title",
    [
        "Gaia: a fail-safe maintainer for sailors",  # `ai` inside words
        "Tidying up the mcpserver repo",  # not the whole word
        "Reactive programming in the small",  # `react` is only a prefix
        "Why I react badly to rewrites",  # the verb, lowercase
        "Ragnarok, a game engine",  # `rag` is only a prefix
    ],
)
def test_only_whole_words_match(title):
    assert MATCHER.match(title) == ()


def test_ambiguous_terms_are_ignored_even_when_they_are_in_the_vocabulary():
    assert MATCHER.match("Show HN: A bot that posts the API changelog on the web") == ()
    assert MATCHER.match("Show HN: Skills for coding agents") == ("coding-agents",)


def test_more_ambiguous_terms_can_be_configured():
    assert MATCHER.match("Cheap SEO audits") == ("seo",)
    ignoring = ThemeMatcher(VOCABULARY, ignore=parse_theme_list("SEO, k8s"))
    assert ignoring.match("Cheap SEO audits") == ()
    assert ignoring.match("Running Postgres on K8s") == ("postgresql",)  # `k8s` names kubernetes: ignored as a theme


def test_synonyms_and_spellings_of_a_known_theme_match():
    assert MATCHER.match("Running Postgres on K8s") == ("postgresql", "kubernetes")
    assert MATCHER.match("A self hosted alternative") == ("self-hosted",)
    assert MATCHER.match("Self-Hosted everything") == ("self-hosted",)
    assert MATCHER.match("Next.js 16 and Node.js 26") == ("nextjs", "nodejs")
    assert MATCHER.match("Speeding up ML training") == ("machine-learning",)


def test_plurals_match_too():
    matcher = ThemeMatcher({"cli", "git", "mcp", "ai", "kubernetes"})
    assert matcher.match("Five CLIs for Git") == ("cli", "git")
    assert matcher.match("Many MCPs, one Kubernetes") == ("mcp", "kubernetes")
    assert matcher.match("Seven AIs") == ()  # too short for a plural to be safe
    assert matcher.match("Clinic notes, clisp and Gitsy") == ()  # still whole words only


def test_a_synonym_only_matches_when_its_theme_is_known():
    assert ThemeMatcher({"seo"}).match("Running Postgres on K8s") == ()


def test_products_that_are_also_words_need_their_own_capitalisation():
    assert MATCHER.match("Cursor 3 is out") == ("cursor",)
    assert MATCHER.match("How to move the cursor to the end of the line") == ()
    assert MATCHER.match("A tiling manager for Windows") == ("windows",)
    assert MATCHER.match("Cutting windows out of a wall") == ()
    assert MATCHER.match("Building a UI with reactjs") == ("react",)  # a synonym is unambiguous


def test_an_empty_vocabulary_matches_nothing():
    assert ThemeMatcher(set()).match("MCP, LLM and AI agents") == ()


def test_every_dotted_synonym_resolves_to_a_theme():
    for variant, theme in SYNONYMS.items():
        if "." in variant:
            assert ThemeMatcher({theme}).match(f"About {variant} today") == (theme,)


# --- vocabulary from the database -------------------------------------------------

NOW = datetime.now(timezone.utc)


def _add(db, sid, source, themes, collected_days_ago=1):
    db.add(SignalRecord(
        id=sid, source=source, signal_type="trend", title="t", url=f"https://x/{sid}",
        tags=[], themes=themes, metric=1, metric_label="m", published_at=NOW,
        collected_at=NOW - timedelta(days=collected_days_ago)))


def test_vocabulary_needs_enough_signals_of_other_sources(db_session):
    for i in range(3):
        _add(db_session, i, "github", ["llm", "mcp"] if i == 0 else ["llm"])
    _add(db_session, 10, "devto", ["mcp"])
    _add(db_session, 20, "hackernews", ["only-hn", "llm"])  # its own guesses don't count
    _add(db_session, 30, "github", ["old"], collected_days_ago=60)
    db_session.commit()

    since = NOW - timedelta(days=30)
    assert theme_vocabulary(db_session, exclude_source="hackernews", since=since, min_signals=3) == {"llm"}
    assert theme_vocabulary(db_session, exclude_source="hackernews", since=since, min_signals=2) == {"llm", "mcp"}
    assert theme_vocabulary(db_session, exclude_source="hackernews", since=since, min_signals=1) == {
        "llm", "mcp"
    }
    assert "old" in theme_vocabulary(
        db_session, exclude_source="hackernews", since=NOW - timedelta(days=90), min_signals=1
    )


# --- the source -------------------------------------------------------------------

def _response(payload):
    resp = MagicMock()
    resp.json.return_value = payload
    resp.raise_for_status.return_value = None
    return resp


def _hit(object_id, title):
    return {"objectID": object_id, "title": title, "points": 10, "created_at_i": 1763640000}


def test_hackernews_signals_carry_the_themes_found_in_their_titles():
    calls = []

    def loader(min_signals):
        calls.append(min_signals)
        return {"llm", "mcp", "api"}

    source = HackerNewsSource(window_days=7, vocabulary_loader=loader, vocabulary_min_signals=4)
    payload = {"hits": [
        _hit("1", "A Rust MCP server for LLM tools"),
        _hit("2", "Rust and the API"),
    ]}
    with patch.object(source._session, "get", return_value=_response(payload)):
        first = source.fetch_topic("rust", 10)
        second = source.fetch_topic("rust", 10)

    assert [s.themes for s in first] == [("mcp", "llm"), ()]
    assert [s.tags for s in first] == [("rust",), ("rust",)]  # the language axis is unchanged
    assert [s.themes for s in second] == [("mcp", "llm"), ()]
    assert calls == [4]  # the vocabulary is read once per collection, not once per topic


def test_hackernews_uses_the_configured_ambiguous_terms(monkeypatch):
    from config.settings import settings

    monkeypatch.setattr(settings, "signals_theme_ambiguous_terms", "LLMs")
    source = HackerNewsSource(window_days=7, vocabulary_loader=lambda n: {"llm", "mcp"})
    payload = {"hits": [_hit("1", "Rust, MCP and LLM")]}
    with patch.object(source._session, "get", return_value=_response(payload)):
        [signal] = source.fetch_topic("rust", 10)
    assert signal.themes == ("mcp",)


def test_the_default_vocabulary_survives_a_database_failure(monkeypatch):
    from db import session as db_session_module

    def boom():
        raise RuntimeError("db down")

    monkeypatch.setattr(db_session_module, "SessionLocal", boom)
    assert real_load_vocabulary(3) == set()


def test_hackernews_is_not_listed_as_a_source_without_themes():
    from collector.signals.registry import sources_without_themes

    assert set(sources_without_themes()) == {"reddit"}
