from collector.signals import registry
from config.settings import settings


def _set_flags(monkeypatch, github, stackoverflow, reddit):
    monkeypatch.setattr(settings, "signals_github_enabled", github)
    monkeypatch.setattr(settings, "signals_stackoverflow_enabled", stackoverflow)
    monkeypatch.setattr(settings, "signals_reddit_enabled", reddit)


def test_only_enabled_sources_are_built(monkeypatch):
    _set_flags(monkeypatch, github=True, stackoverflow=False, reddit=False)
    sources, skipped = registry.build_enabled_sources()
    assert [s.name for s in sources] == ["github"]
    assert skipped == []


def test_all_disabled_builds_nothing(monkeypatch):
    _set_flags(monkeypatch, False, False, False)
    assert registry.build_enabled_sources() == ([], [])


def test_enabled_reddit_without_credentials_is_skipped(monkeypatch):
    _set_flags(monkeypatch, False, False, True)
    monkeypatch.setattr(settings, "reddit_client_id", "")
    monkeypatch.setattr(settings, "reddit_client_secret", "")
    sources, skipped = registry.build_enabled_sources()
    assert sources == []
    assert skipped == [{"source": "reddit", "type": "pain", "skipped": "not configured"}]


def test_enabled_reddit_with_credentials_is_built(monkeypatch):
    _set_flags(monkeypatch, False, False, True)
    monkeypatch.setattr(settings, "reddit_client_id", "id")
    monkeypatch.setattr(settings, "reddit_client_secret", "secret")
    sources, skipped = registry.build_enabled_sources()
    assert [s.name for s in sources] == ["reddit"]
    assert skipped == []


def test_list_sources_reports_toggle_and_configuration(monkeypatch):
    _set_flags(monkeypatch, True, False, True)
    monkeypatch.setattr(settings, "reddit_client_id", "")
    by_name = {s["name"]: s for s in registry.list_sources()}
    assert by_name["github"] == {"name": "github", "type": "trend", "enabled": True, "configured": True}
    assert by_name["stackoverflow"]["enabled"] is False
    assert by_name["reddit"]["type"] == "pain"
    assert by_name["reddit"]["enabled"] is True and by_name["reddit"]["configured"] is False
