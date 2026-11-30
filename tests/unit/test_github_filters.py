import time
from datetime import date
from unittest.mock import MagicMock

import pytest

from collector.signals import junk
from collector.signals.sources import github as github_module
from collector.signals.sources.github import GitHubSource
from db.famous_repos import famous_full_names
from db.models import Repository, RepositorySnapshot


def _repo(name="cool-tool", owner="acme", stars=300, license="mit", topics=(), **extra):
    repo = {
        "name": name, "full_name": f"{owner}/{name}", "description": "A real project",
        "html_url": f"https://github.com/{owner}/{name}", "topics": list(topics),
        "stargazers_count": stars, "pushed_at": "2026-11-20T10:00:00Z",
        "license": {"key": license} if license else None,
        "is_template": False, "mirror_url": None,
    }
    repo.update(extra)
    return repo


@pytest.fixture(autouse=True)
def _clear_readme_cache():
    github_module._readme_cache.clear()
    yield
    github_module._readme_cache.clear()


def _source(items, readme_size=2000, **kwargs):
    client = MagicMock()
    client.search_repositories.return_value = {"items": items}
    client.get_readme_size.return_value = readme_size
    defaults = dict(min_readme_bytes=500, blocklist_top_n=0, require_license=True, exclude_junk=True)
    defaults.update(kwargs)
    return GitHubSource(client=client, **defaults), client


# --- junk rules ---------------------------------------------------------------

@pytest.mark.parametrize(
    "repo, expected",
    [
        (_repo("awesome-python"), "awesome-list"),
        (_repo("Awesome_Rust"), "awesome-list"),
        (_repo("my-list", topics=["awesome", "python"]), "awesome-list"),
        (_repo("my-list", topics=["awesome-list"]), "awesome-list"),
        (_repo("python-course-2026"), "course/tutorial"),
        (_repo("learn-rust"), "course/tutorial"),
        (_repo("web", topics=["tutorial"]), "course/tutorial"),
        (_repo("bootcamp-notes"), "course/tutorial"),
        (_repo("dotfiles"), "dotfiles"),
        (_repo("lucas-dotfiles"), "dotfiles"),
        (_repo("cfg", topics=["dotfiles"]), "dotfiles"),
        (_repo("linux-mirror"), "mirror"),
        (_repo("kernel", mirror_url="https://git.example/kernel"), "mirror"),
        (_repo("kernel", description="Mirror of the upstream repository"), "mirror"),
        (_repo("kernel", description="A read-only mirror of x"), "mirror"),
        (_repo("fastapi-template"), "template"),
        (_repo("py-boilerplate"), "template"),
        (_repo("proj", is_template=True), "template"),
        (_repo("proj", topics=["cookiecutter"]), "template"),
    ],
)
def test_junk_rules(repo, expected):
    assert junk.junk_reason(repo) == expected


@pytest.mark.parametrize(
    "repo",
    [
        _repo("awesomewm"),  # a window manager, not a list
        _repo("machine-learning-kit"),  # "learning" alone is not a course
        _repo("templater"),  # only whole words count
        _repo("mirrorball"),
        _repo("learnable-hashing"),
        _repo("fast-api", description="Mirrors requests to a backup service"),
        _repo("coursera-dl-tools" if False else "sync-tool"),
    ],
)
def test_real_projects_are_not_junk(repo):
    assert junk.junk_reason(repo) is None


def test_extra_junk_words_apply_to_names_and_topics():
    assert junk.junk_reason(_repo("my-leetcode-solutions"), ["leetcode"]) == "course/tutorial"
    assert junk.junk_reason(_repo("x", topics=["leetcode"]), ["leetcode"]) == "course/tutorial"
    assert junk.junk_reason(_repo("my-leetcode-solutions")) is None


# --- source filtering ---------------------------------------------------------

def test_source_drops_junk_and_unlicensed_repositories():
    items = [
        _repo("awesome-go"), _repo("good-one"), _repo("no-license", license=None),
        _repo("dotfiles"), _repo("another-good"),
    ]
    source, _ = _source(items)
    assert [s.url.rsplit("/", 1)[-1] for s in source.fetch_topic("go", 10)] == [
        "good-one", "another-good",
    ]


def test_license_requirement_can_be_turned_off():
    source, _ = _source([_repo("no-license", license=None)], require_license=False)
    assert len(source.fetch_topic("go", 5)) == 1


def test_junk_filter_can_be_turned_off():
    source, _ = _source([_repo("awesome-go")], exclude_junk=False)
    assert len(source.fetch_topic("go", 5)) == 1


def test_source_overfetches_and_keeps_only_the_wanted_number():
    items = [_repo(f"project-{i}", stars=900 - i) for i in range(30)]
    source, client = _source(items)
    signals = source.fetch_topic("python", 4)
    assert client.search_repositories.call_args.kwargs["per_page"] == 20  # 4 * 5
    assert [s.metric for s in signals] == [900, 899, 898, 897]  # best stars first


# --- README -------------------------------------------------------------------

def test_short_or_missing_readme_is_dropped():
    sizes = {"acme/tiny": 40, "acme/missing": 0, "acme/solid": 5000}
    source, client = _source([_repo("tiny"), _repo("missing"), _repo("solid")])
    client.get_readme_size.side_effect = lambda full_name: sizes[full_name]
    assert [s.title.split(" ")[0] for s in source.fetch_topic("go", 5)] == ["acme/solid"]


def test_readme_is_only_checked_for_repositories_that_passed_the_cheap_filters():
    items = [_repo("awesome-x"), _repo("no-license", license=None), _repo("ok")]
    source, client = _source(items)
    source.fetch_topic("go", 5)
    assert [c.args[0] for c in client.get_readme_size.call_args_list] == ["acme/ok"]


def test_readme_checks_stop_once_enough_signals_were_found():
    items = [_repo(f"p{i}") for i in range(10)]
    source, client = _source(items)
    assert len(source.fetch_topic("go", 2)) == 2
    assert client.get_readme_size.call_count == 2


def test_readme_results_are_cached_between_cycles():
    source, client = _source([_repo("ok")])
    source.fetch_topic("go", 5)
    source2, client2 = _source([_repo("ok")])
    source2.fetch_topic("go", 5)
    assert client.get_readme_size.call_count == 1
    assert client2.get_readme_size.call_count == 0


def test_stale_readme_cache_entries_are_checked_again():
    github_module._readme_cache["acme/ok"] = (time.time() - 8 * 86400, 10)
    source, client = _source([_repo("ok")])
    assert len(source.fetch_topic("go", 5)) == 1
    assert client.get_readme_size.call_count == 1


def test_readme_check_can_be_turned_off():
    source, client = _source([_repo("ok")], min_readme_bytes=0)
    assert len(source.fetch_topic("go", 5)) == 1
    client.get_readme_size.assert_not_called()


def test_failing_readme_endpoint_keeps_repositories_and_stops_checking(caplog):
    source, client = _source([_repo("a"), _repo("b"), _repo("c")])
    client.get_readme_size.side_effect = RuntimeError("rate limited")
    with caplog.at_level("WARNING", logger="meridian.signals"):
        assert len(source.fetch_topic("go", 5)) == 3
    assert client.get_readme_size.call_count == 1  # not hammered
    assert any("README check failed" in r.getMessage() for r in caplog.records)


# --- blocklist ----------------------------------------------------------------

def test_famous_repositories_from_the_collector_are_blocklisted():
    loader = MagicMock(return_value={"acme/famous"})
    source, _ = _source(
        [_repo("famous"), _repo("rising")], blocklist_top_n=100, blocklist_loader=loader,
    )
    signals = source.fetch_topic("python", 5)
    assert [s.url.rsplit("/", 1)[-1] for s in signals] == ["rising"]
    loader.assert_called_once_with("python", 100)


def test_blocklist_is_loaded_once_per_topic():
    loader = MagicMock(return_value=set())
    source, _ = _source([_repo("x")], blocklist_top_n=100, blocklist_loader=loader)
    source.fetch_topic("python", 5)
    source.fetch_topic("python", 5)
    source.fetch_topic("go", 5)
    assert [c.args[0] for c in loader.call_args_list] == ["python", "go"]


def test_blocklist_off_never_touches_the_database():
    loader = MagicMock()
    source, _ = _source([_repo("x")], blocklist_top_n=0, blocklist_loader=loader)
    source.fetch_topic("python", 5)
    loader.assert_not_called()


def test_blocklist_matching_ignores_case():
    source, _ = _source(
        [_repo("Famous", owner="Acme")], blocklist_top_n=10,
        blocklist_loader=lambda lang, n: {"acme/famous"},
    )
    assert source.fetch_topic("python", 5) == []


def test_default_loader_survives_a_database_failure(monkeypatch, caplog):
    import db.session

    def boom():
        raise RuntimeError("db down")

    monkeypatch.setattr(db.session, "SessionLocal", boom)
    with caplog.at_level("WARNING", logger="meridian.signals"):
        assert github_module._load_famous("python", 100) == set()
    assert any("blocklist" in r.getMessage() for r in caplog.records)


def test_default_loader_survives_a_failing_query(monkeypatch, caplog):
    import db.famous_repos
    import db.session

    session = MagicMock()
    monkeypatch.setattr(db.session, "SessionLocal", lambda: session)
    monkeypatch.setattr(
        db.famous_repos, "famous_full_names",
        MagicMock(side_effect=RuntimeError("relation does not exist")),
    )
    with caplog.at_level("WARNING", logger="meridian.signals"):
        assert github_module._load_famous("python", 100) == set()
    session.close.assert_called_once()


def test_famous_full_names_is_the_stored_top_n_by_latest_stars(db_session):
    def add(i, name, language, stars, day=date(2026, 11, 20)):
        db_session.add(Repository(id=i, full_name=name, name=name.split("/")[1],
                                  language=language, owner_login="x", html_url="u"))
        db_session.add(RepositorySnapshot(id=i, repository_id=i, snapshot_date=day,
                                          stars_count=stars))

    add(1, "a/first", "Python", 500_000)
    add(2, "b/Second", "python", 300_000)
    add(3, "c/third", "Python", 200_000)
    add(4, "d/other-language", "Rust", 900_000)
    # Latest snapshot wins: this repo fell out of the top after an older high count.
    add(5, "e/fell", "Python", 100)
    db_session.add(RepositorySnapshot(id=50, repository_id=5, snapshot_date=date(2026, 11, 1),
                                      stars_count=900_000))
    db_session.commit()

    assert famous_full_names(db_session, "Python", 2) == {"a/first", "b/second"}
    assert famous_full_names(db_session, "python", 10) == {
        "a/first", "b/second", "c/third", "e/fell"
    }
    assert famous_full_names(db_session, "python", 0) == set()
    assert famous_full_names(db_session, "go", 10) == set()


# --- diagnostics --------------------------------------------------------------

def test_everything_filtered_out_warns_with_the_reasons(caplog):
    source, _ = _source([_repo("awesome-x"), _repo("nolic", license=None)])
    with caplog.at_level("WARNING", logger="meridian.signals"):
        assert source.fetch_topic("go", 5) == []
    message = caplog.records[-1].getMessage()
    assert "found 2 repositories" in message and "every one was filtered out" in message
    assert "awesome-list" in message and "no license" in message
