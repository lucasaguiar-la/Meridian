from datetime import date
from unittest.mock import MagicMock, patch

import pytest

from collector.github_client import GitHubClient, build_search_query
from collector.signals.sources import GitHubSource
from config.settings import Settings

TODAY = date(2026, 12, 6)


def test_off_leaves_the_query_unchanged():
    assert build_search_query("python", today=TODAY) == "language:python stars:>50"
    assert build_search_query("python", help_wanted="off", today=TODAY) == "language:python stars:>50"


@pytest.mark.parametrize(
    "mode, qualifiers",
    [
        ("help-wanted", "help-wanted-issues:>0"),
        ("good-first-issue", "good-first-issues:>0"),
        ("both", "help-wanted-issues:>0 good-first-issues:>0"),
    ],
)
def test_each_mode_adds_its_qualifiers(mode, qualifiers):
    query = build_search_query("go", help_wanted=mode, created_within_days=30, today=TODAY)
    assert query == f"language:go stars:>50 {qualifiers} created:>2026-11-06"


def test_unknown_mode_is_refused():
    with pytest.raises(ValueError, match="help_wanted"):
        build_search_query("go", help_wanted="up-for-grabs")


def test_search_sends_the_qualifier():
    client = GitHubClient(token="x")
    with patch.object(client, "_get", return_value={"items": []}) as get:
        client.search_repositories("python", help_wanted="help-wanted")
    assert "help-wanted-issues:>0" in get.call_args.kwargs["params"]["q"]


def test_source_passes_its_mode_to_the_search():
    client = MagicMock()
    client.search_repositories.return_value = {"items": []}
    source = GitHubSource(client=client, help_wanted="both", blocklist_loader=lambda t, n: set())
    source.fetch_topic("python", 5)
    assert client.search_repositories.call_args.kwargs["help_wanted"] == "both"


def test_source_defaults_to_the_setting(monkeypatch):
    from config.settings import settings

    monkeypatch.setattr(settings, "signals_github_help_wanted", "good-first-issue")
    client = MagicMock()
    client.search_repositories.return_value = {"items": []}
    GitHubSource(client=client, blocklist_loader=lambda t, n: set()).fetch_topic("go", 5)
    assert client.search_repositories.call_args.kwargs["help_wanted"] == "good-first-issue"


def test_empty_search_explains_the_exact_label_names(caplog):
    client = MagicMock()
    client.search_repositories.return_value = {"items": []}
    source = GitHubSource(client=client, help_wanted="help-wanted", blocklist_loader=lambda t, n: set())
    with caplog.at_level("WARNING", logger="meridian.signals"):
        source.fetch_topic("go", 5)
    assert "help-wanted-issues:>0" in caplog.text and "exactly" in caplog.text


def test_setting_defaults_to_off_and_rejects_other_values():
    assert Settings(_env_file=None).signals_github_help_wanted == "off"
    assert Settings(_env_file=None, signals_github_help_wanted="both").signals_github_help_wanted == "both"
    with pytest.raises(ValueError):
        Settings(_env_file=None, signals_github_help_wanted="yes")
