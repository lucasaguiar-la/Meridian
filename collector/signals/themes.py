"""Themes of a signal, kept apart from its language.

A signal sits on two axes. The language is the one it was searched under
(`Signal.topic`, one per search). The themes are what the item says about
itself: a GitHub repository's topics, a dev.to article's tags, a Stack Overflow
question's tags. Those lists mix both axes (`python`, `fastapi`, `web`) and the
sources spell things differently (`llm`/`llms`, `k8s`/`kubernetes`), so each
tag goes through `extract_themes`:

1. it is lowercased and spaces or underscores become hyphens;
2. a language name (`python`, `cpp`, `php`, `css`...) is dropped: it belongs to
   the language axis, whether or not that language is one of the searched ones,
   and so is a language version (`python-3.15`, `java-21`);
3. a synonym becomes its canonical theme (`SYNONYMS`);
4. a generic tag (`webdev`, `beginners`, `opensource`...) is dropped
   (`GENERIC_THEMES`): it says nothing about what the item is.

Hacker News stories have no tags: their themes come from matching the title
against the themes above (`theme_matching.py`). The other sources' tags are not
themes (a subreddit, an issue label such as `enhancement`), so those signals carry
no themes.
"""
from typing import Iterable, Optional

from collector.languages import SUPPORTED_LANGUAGES, get_active_languages

# Other spellings of a language that sources use as tags (dev.to has no `c++`).
LANGUAGE_TAG_SPELLINGS = frozenset({"cpp", "csharp", "golang", "python3", "js", "ts"})

# Languages (and language-like tags) beyond the searched ones. They are not themes
# even when the collector does not search them.
OTHER_LANGUAGES = frozenset(
    {
        "php", "ruby", "scala", "dart", "lua", "perl", "haskell", "elixir", "erlang",
        "clojure", "groovy", "ocaml", "fsharp", "julia", "zig", "r", "c", "objective-c",
        "bash", "shell", "powershell", "sql", "html", "css",
    }
)

KNOWN_LANGUAGE_TAGS = frozenset(SUPPORTED_LANGUAGES) | LANGUAGE_TAG_SPELLINGS | OTHER_LANGUAGES

# Tags that fit nearly anything: dev.to audience tags, challenge and event tags,
# and GitHub topics that every project could carry.
GENERIC_THEMES = frozenset(
    {
        "webdev", "web-development", "programming", "coding", "code", "software",
        "software-development", "software-engineering", "softwareengineering",
        "development", "dev", "developer", "developers", "tech", "technology", "news",
        "showdev", "tutorial", "tutorials", "beginners", "beginner", "learning",
        "learn", "tips", "productivity", "career", "discuss", "devjournal", "codenewbie",
        "opensource", "open-source", "oss", "github", "project", "projects", "app",
        "tool", "tools", "library", "framework", "hacktoberfest", "100daysofcode",
        "devchallenge", "challenge", "help-wanted", "good-first-issue",
    }
)

# canonical theme -> the other ways the sources write it (already hyphenated).
_SYNONYM_GROUPS: dict[str, tuple[str, ...]] = {
    "ai": ("artificial-intelligence",),
    "ai-agents": ("ai-agent", "agents", "agent", "agentic-ai", "agentic", "aiagents"),
    "coding-agents": ("coding-agent", "ai-coding-agent", "ai-coding-agents"),
    "multi-agent": ("multi-agents", "multiagent"),
    "llm": ("llms", "large-language-model", "large-language-models"),
    "generative-ai": ("genai", "gen-ai"),
    "machine-learning": ("machinelearning", "ml"),
    "deep-learning": ("deeplearning",),
    "mcp": ("mcp-server", "mcp-servers", "mcp-client", "model-context-protocol"),
    "rag": ("retrieval-augmented-generation",),
    "vector-database": ("vectordb", "vector-db", "vector-databases"),
    "kubernetes": ("k8s",),
    "devops": ("dev-ops",),
    "ci-cd": ("cicd", "ci-cd-pipeline"),
    "self-hosted": ("selfhosted", "self-host"),
    "local-first": ("localfirst",),
    "developer-tools": ("devtools", "dev-tools", "developer-tool"),
    "cli": ("command-line", "command-line-tool", "command-line-tools", "cli-tool", "cli-app"),
    "gamedev": ("game-dev", "game-development"),
    "react": ("reactjs", "react-js", "react.js"),
    "nodejs": ("node", "node-js", "node.js"),
    "vue": ("vuejs", "vue-js", "vue.js"),
    "nextjs": ("next-js", "next.js"),
    "postgresql": ("postgres",),
    "webassembly": ("wasm", "web-assembly"),
    "electron": ("electronjs",),
    "macos": ("mac-os", "osx"),
    "tailwindcss": ("tailwind",),
}

SYNONYMS: dict[str, str] = {
    variant: canonical for canonical, variants in _SYNONYM_GROUPS.items() for variant in variants
}


def _clean(tag: str) -> str:
    return "-".join(str(tag).strip().lower().replace("_", " ").split())


def normalize_theme(tag: str) -> str:
    """The canonical spelling of a tag (synonyms merged), without any filtering."""
    cleaned = _clean(tag)
    return SYNONYMS.get(cleaned, cleaned)


def parse_theme_list(value: str) -> tuple[str, ...]:
    """A comma-separated setting read in the spelling of themes: `k8s`, `Machine Learning`."""
    return tuple(dict.fromkeys(t for t in (normalize_theme(v) for v in value.split(",")) if t))


def theme_categories(value: Optional[str] = None) -> tuple[str, ...]:
    """The configured categories (default: `SIGNALS_THEME_CATEGORIES`), canonical.

    Categories are themes too broad to rank.
    """
    from config.settings import settings

    return parse_theme_list(settings.signals_theme_categories if value is None else value)


def extract_themes(
    tags: Iterable[str], languages: Optional[Iterable[str]] = None
) -> tuple[str, ...]:
    """The tags of an item that are themes: canonical, in order, without repeats.

    Language names are dropped: the known ones, their other spellings and
    `languages` (default: the configured `LANGUAGES`, which can list more).
    """
    extra = get_active_languages() if languages is None else languages
    excluded = KNOWN_LANGUAGE_TAGS | {_clean(lang) for lang in extra}
    themes: list[str] = []
    for tag in tags:
        theme = _clean(tag)
        if not theme or theme in excluded:
            continue
        language, _, version = theme.partition("-")
        if language in excluded and version[:1].isdigit():  # python-3.15, java-21
            continue
        theme = SYNONYMS.get(theme, theme)
        if theme in GENERIC_THEMES or theme in excluded:
            continue
        themes.append(theme)
    return tuple(dict.fromkeys(themes))
