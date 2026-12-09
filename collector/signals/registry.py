"""Registry of signal sources and their on/off toggles.

A source named `x` is enabled by the setting `signals_x_enabled`
(env var SIGNALS_X_ENABLED). To add a source: write the adapter, register it in
SOURCES and add the matching `signals_<name>_enabled` flag to the settings.
"""
from config.settings import settings

from collector.signals.base import SignalSource
from collector.signals.sources import (
    DevToSource,
    GitHubIssuesSource,
    GitHubSource,
    HackerNewsSource,
    RedditSource,
    StackOverflowSource,
)

SOURCES: dict[str, type[SignalSource]] = {
    GitHubSource.name: GitHubSource,
    GitHubIssuesSource.name: GitHubIssuesSource,
    StackOverflowSource.name: StackOverflowSource,
    HackerNewsSource.name: HackerNewsSource,
    DevToSource.name: DevToSource,
    RedditSource.name: RedditSource,
}


def is_enabled(name: str) -> bool:
    return bool(getattr(settings, f"signals_{name}_enabled", False))


def cumulative_sources() -> list[str]:
    """Names of the sources whose metric accumulates (growth speed applies)."""
    return [name for name, cls in SOURCES.items() if cls.cumulative_metric]


def non_analytics_sources() -> list[str]:
    """Sources left out of the per-topic analytics, enabled or not (old rows stay)."""
    return [name for name, cls in SOURCES.items() if not cls.in_topic_analytics]


def sources_without_themes() -> dict[str, str]:
    """{source: reason} for the per-topic sources whose signals carry no themes."""
    return {
        name: cls.no_themes_reason
        for name, cls in SOURCES.items()
        if cls.no_themes_reason and cls.in_topic_analytics
    }


def list_sources() -> list[dict]:
    """Every known source with its toggle state and whether it can run."""
    return [
        {
            "name": name,
            "type": cls.signal_type.value,
            "enabled": is_enabled(name),
            "configured": cls().is_configured(),
        }
        for name, cls in SOURCES.items()
    ]


def build_enabled_sources() -> tuple[list[SignalSource], list[dict]]:
    """Instantiate enabled and configured sources.

    Returns (sources, skipped), where `skipped` reports enabled sources that
    can't run yet (missing credentials). Disabled sources are left out entirely.
    """
    sources: list[SignalSource] = []
    skipped: list[dict] = []
    for name, cls in SOURCES.items():
        if not is_enabled(name):
            continue
        source = cls()
        if source.is_configured():
            sources.append(source)
        else:
            skipped.append({"source": name, "type": cls.signal_type.value, "skipped": "not configured"})
    return sources, skipped
