"""Regression set: real signals and the themes a person expects for each.

`tests/fixtures/theme_signals.json` holds signals collected by Meridian (GitHub,
dev.to, Stack Overflow, Hacker News) with `expected_themes` written by hand from
the title and the tags. The same file is the evaluation set of the Phase 3 LLM
labelling, which refines these themes instead of starting from nothing.

When a case fails, decide who is wrong: the code (fix it) or the label (edit the
fixture, and say why in `note`). To add a case, copy a real signal and label it
before running the test.
"""
import json
from pathlib import Path

import pytest

from collector.signals.theme_matching import ThemeMatcher
from collector.signals.themes import GENERIC_THEMES, KNOWN_LANGUAGE_TAGS, extract_themes, normalize_theme

FIXTURE = json.loads((Path(__file__).parent.parent / "fixtures" / "theme_signals.json").read_text())
SIGNALS = FIXTURE["signals"]
MATCHER = ThemeMatcher(FIXTURE["vocabulary"])

# Sources whose items carry the tags themes are taken from; the others are read from the title.
TAGGED_SOURCES = {"github", "devto", "stackoverflow"}


def themes_of(signal: dict) -> tuple[str, ...]:
    """The themes the collector would give this signal."""
    if signal["source"] in TAGGED_SOURCES:
        return extract_themes(signal["tags"])
    return MATCHER.match(signal["title"])


@pytest.mark.parametrize("signal", SIGNALS, ids=[s["id"] for s in SIGNALS])
def test_themes_match_what_a_person_expects(signal):
    got, expected = set(themes_of(signal)), set(signal["expected_themes"])
    assert got == expected, (
        f"{signal['title']!r}\n  missing: {sorted(expected - got)}\n  unexpected: {sorted(got - expected)}"
        + (f"\n  note: {signal['note']}" if "note" in signal else "")
    )


def test_themes_come_out_once_each():
    for signal in SIGNALS:
        themes = themes_of(signal)
        assert len(themes) == len(set(themes)), signal["id"]


# --- the set itself ---------------------------------------------------------------

def test_the_set_is_about_twenty_real_signals_from_every_source():
    assert 20 <= len(SIGNALS) <= 30
    assert {s["source"] for s in SIGNALS} == TAGGED_SOURCES | {"hackernews"}
    assert len({s["id"] for s in SIGNALS}) == len(SIGNALS)
    for signal in SIGNALS:
        assert signal["url"].startswith("https://") and signal["title"] and signal["language"]


def test_the_set_has_cases_that_must_come_out_empty_and_cases_with_several_themes():
    sizes = [len(s["expected_themes"]) for s in SIGNALS]
    assert sizes.count(0) >= 2 and max(sizes) >= 6


def test_expected_themes_are_written_in_the_canonical_spelling():
    for signal in SIGNALS:
        for theme in signal["expected_themes"]:
            assert normalize_theme(theme) == theme, (signal["id"], theme)
            assert theme not in GENERIC_THEMES | KNOWN_LANGUAGE_TAGS, (signal["id"], theme)


def test_hacker_news_expectations_stay_inside_the_vocabulary():
    for signal in SIGNALS:
        if signal["source"] == "hackernews":
            assert set(signal["expected_themes"]) <= set(FIXTURE["vocabulary"]), signal["id"]
            assert signal["tags"] == []  # a story has no tags: only the title is read
