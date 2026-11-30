"""Heuristics that drop non-project repositories from the GitHub source.

A search for "rising" repositories still returns plenty of things that aren't
projects: awesome-lists, courses and tutorials, dotfiles, mirrors, templates.
`junk_reason` names the first rule a repository trips, or None. Names are
split into words (`my-dotfiles` -> `my`, `dotfiles`) so `machine-learning-kit`
isn't mistaken for a "learn" repository. These are heuristics: a legitimate
project can occasionally trip one, and extra words can be added through
`SIGNALS_GITHUB_JUNK_WORDS`.
"""
import re
from typing import Iterable, Optional

_WORD_SPLIT = re.compile(r"[-_.\s]+")

COURSE_WORDS = frozenset(
    {"course", "courses", "tutorial", "tutorials", "bootcamp", "workshop",
     "lesson", "lessons", "learn", "cheatsheet", "cheatsheets", "coursework"}
)
COURSE_TOPICS = frozenset(
    {"course", "courses", "tutorial", "tutorials", "bootcamp", "lessons",
     "coursework", "udemy", "100daysofcode", "learn-to-code"}
)
DOTFILE_WORDS = frozenset({"dotfiles", "dotfile"})
DOTFILE_TOPICS = frozenset({"dotfiles", "dotfile", "dot-files"})
MIRROR_WORDS = frozenset({"mirror"})
MIRROR_TOPICS = frozenset({"mirror"})
TEMPLATE_WORDS = frozenset(
    {"template", "templates", "boilerplate", "starter", "skeleton", "cookiecutter"}
)
TEMPLATE_TOPICS = frozenset(
    {"template", "templates", "boilerplate", "starter-template", "starter-kit",
     "cookiecutter", "project-template"}
)
MIRROR_DESCRIPTION = re.compile(r"^\s*(a\s+|the\s+|read-only\s+)*mirror\s+of\b", re.I)


def _words(name: str) -> list[str]:
    return [w for w in _WORD_SPLIT.split(name.lower()) if w]


def junk_reason(repo: dict, extra_words: Iterable[str] = ()) -> Optional[str]:
    """Why `repo` (a GitHub search item) is not a real project, or None."""
    name = repo.get("name") or (repo.get("full_name") or "").split("/")[-1]
    words = _words(name)
    topics = {str(t).lower() for t in repo.get("topics") or []}
    extra = {w.lower() for w in extra_words}

    if (words and words[0] == "awesome") or any(t.startswith("awesome") for t in topics):
        return "awesome-list"
    if set(words) & (COURSE_WORDS | extra) or topics & (COURSE_TOPICS | extra):
        return "course/tutorial"
    if set(words) & DOTFILE_WORDS or topics & DOTFILE_TOPICS:
        return "dotfiles"
    if (
        repo.get("mirror_url")
        or set(words) & MIRROR_WORDS
        or topics & MIRROR_TOPICS
        or MIRROR_DESCRIPTION.match(repo.get("description") or "")
    ):
        return "mirror"
    if repo.get("is_template") or set(words) & TEMPLATE_WORDS or topics & TEMPLATE_TOPICS:
        return "template"
    return None
