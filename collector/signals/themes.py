"""Themes of a signal, kept apart from its language.

A signal sits on two axes. The language is the one it was searched under
(`Signal.topic`, one per search). The themes are what the item says about
itself: a GitHub repository's topics, a dev.to article's tags, a Stack Overflow
question's tags. Those lists mix both axes (`python`, `fastapi`, `web`), so the
language names are taken out and the rest is kept as themes.

Hacker News stories have no tags, and the other sources' tags are not themes
(a subreddit, an issue label such as `enhancement`), so their signals carry no
themes.
"""
from typing import Iterable, Optional

from collector.languages import SUPPORTED_LANGUAGES, get_active_languages

# Other spellings of a language that sources use as tags (dev.to has no `c++`).
LANGUAGE_TAG_SPELLINGS = frozenset({"cpp", "csharp", "golang"})

KNOWN_LANGUAGE_TAGS = frozenset(SUPPORTED_LANGUAGES) | LANGUAGE_TAG_SPELLINGS


def extract_themes(
    tags: Iterable[str], languages: Optional[Iterable[str]] = None
) -> tuple[str, ...]:
    """The tags of an item that are themes, lowercased, in order, without repeats.

    Language names are dropped: the known ones, their other spellings and
    `languages` (default: the configured `LANGUAGES`, which can list more).
    """
    extra = get_active_languages() if languages is None else languages
    excluded = KNOWN_LANGUAGE_TAGS | {str(lang).strip().lower() for lang in extra}
    themes = (str(tag).strip().lower() for tag in tags)
    return tuple(dict.fromkeys(t for t in themes if t and t not in excluded))
