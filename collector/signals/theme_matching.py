"""Themes for signals that have no tags, matched from their title.

Hacker News stories carry no tags, so their themes are found by looking for the
themes that other sources already use (repository topics, article and question
tags) as whole words in the title. The vocabulary comes from the database, not
from a fixed list: a theme enters it once enough stored signals of other
sources carry it (`theme_vocabulary` in `db/signal_queries.py`).

A title match is a guess, so it is kept conservative:

- whole words only: the match can't start or end inside a word, and `+` and `#`
  count as part of one. `llm` is in "LLMs for code" but not in "fullmllm";
- a plural also matches (`CLIs` is `cli`), for terms of three letters or more;
- hyphens match spaces (`claude-code` is "Claude Code", `self-hosted` is
  "self hosted") and the synonyms of a theme match it (`k8s` is `kubernetes`,
  `Postgres` is `postgresql`);
- the longest term wins: "Claude Code" gives `claude-code`, not also `claude`;
- tags that start with a language (`python-3.15`) belong to the language axis and
  are not matched;
- `AMBIGUOUS_TERMS` are ignored: everyday words (`api`, `skills`, `bot`) that
  turn up as tags but, in a title, mostly mean something else;
- `EXACT_CASE_TERMS` only match in the spelling of the product: `React`, not
  the `ReAct` prompting pattern or the verb.
"""
import re
from typing import Iterable, Optional

from collector.signals.themes import KNOWN_LANGUAGE_TAGS, SYNONYMS, normalize_theme

# Themes that are everyday words or too short to trust in a title. Extend with
# SIGNALS_THEME_AMBIGUOUS_TERMS.
AMBIGUOUS_TERMS = frozenset(
    {
        "api", "bot", "pi", "skills", "methods", "annotations", "offline", "reality",
        "terminology", "chinese", "terminal", "logging", "benchmark", "benchmarks",
        "debugging", "markdown", "graphics", "animation", "3d", "gui", "pdf", "tui",
        "agent", "agents", "node", "data", "web", "cloud", "mobile", "search", "game",
        "games", "music", "video", "design",
    }
)

# Theme -> the one spelling accepted. These are names of products that are also
# words, so only the capitalised form counts.
EXACT_CASE_TERMS = {"react": "React", "cursor": "Cursor", "windows": "Windows"}

_BOUNDARY_BEFORE = r"(?<![\w+#])"
_BOUNDARY_AFTER = r"(?![\w+#])"


def _surface_form(term: str) -> str:
    """Regex for a theme or synonym: a hyphen also matches a space."""
    return r"[-\s]".join(re.escape(part) for part in term.split("-"))


class ThemeMatcher:
    """Finds the known themes a title talks about."""

    def __init__(self, vocabulary: Iterable[str], ignore: Iterable[str] = ()) -> None:
        ignored = AMBIGUOUS_TERMS | {normalize_theme(t) for t in ignore}
        themes = {t for t in (normalize_theme(v) for v in vocabulary) if len(t) > 1}
        themes -= ignored
        # `python-3.15`, `python-import`: Stack Overflow's way of tagging the language itself.
        themes = {t for t in themes if t.split("-")[0] not in KNOWN_LANGUAGE_TAGS}
        self.vocabulary = frozenset(themes)

        # How each written form is read back: "React" or the lowercase, hyphenated form.
        self._theme_of: dict[str, str] = {}
        alternatives: list[tuple[int, str]] = []  # (length, regex)
        for theme in themes:
            variants = [theme, *(v for v, canonical in SYNONYMS.items() if canonical == theme)]
            for variant in variants:
                if len(variant) < 2 or variant in ignored:
                    continue
                exact = EXACT_CASE_TERMS.get(theme) if variant == theme else None
                if exact:
                    alternatives.append((len(exact), re.escape(exact)))
                    self._theme_of[exact] = theme
                else:  # a synonym of an exact-case theme (`reactjs`) is not ambiguous
                    plural = "s?" if len(variant) >= 3 and not variant.endswith("s") else ""
                    alternatives.append((len(variant), f"(?i:{_surface_form(variant)}{plural})"))
                    self._theme_of[variant] = theme
        # Longest first, so the regex prefers "claude code" to "claude".
        alternatives.sort(key=lambda a: (-a[0], a[1]))
        self._pattern: Optional[re.Pattern] = (
            re.compile(
                f"{_BOUNDARY_BEFORE}(?:{'|'.join(a[1] for a in alternatives)}){_BOUNDARY_AFTER}"
            )
            if alternatives
            else None
        )

    def match(self, title: str) -> tuple[str, ...]:
        """The themes found in `title`, in order of appearance, without repeats."""
        if not self._pattern:
            return ()
        found = []
        for hit in self._pattern.finditer(title):
            text = hit.group(0)
            key = text if text in self._theme_of else re.sub(r"[-\s]", "-", text.lower())
            theme = self._theme_of.get(key)
            if theme is None and key.endswith("s"):  # a plural: `clis`
                theme = self._theme_of.get(key[:-1])
            if theme:
                found.append(theme)
        return tuple(dict.fromkeys(found))
