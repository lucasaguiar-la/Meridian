"""GitHub's secondary rate limit, search pacing and the GitHub job lock.

The secondary limit was found in production: bursts of issue searches got a
403 "You have exceeded a secondary rate limit" with quota left and no
Retry-After, which the client took for a permission error.
"""
import threading
import time
from unittest.mock import MagicMock, patch

import pytest

from collector import github_client
from collector.github_client import GitHubClient, RateLimitError, is_secondary_rate_limit
from config.settings import settings

SECONDARY = (
    "You have exceeded a secondary rate limit. Please wait a few minutes before you try again."
)


def _http(status, headers=None, message=None, body=None):
    response = MagicMock()
    response.status_code = status
    response.headers = headers if headers is not None else {"X-RateLimit-Remaining": "25"}
    response.json.return_value = body if body is not None else (
        {"message": message} if message is not None else {}
    )
    return response


# --- secondary limit ----------------------------------------------------------

def test_secondary_limit_is_recognised_by_its_message():
    assert is_secondary_rate_limit(_http(403, message=SECONDARY))
    assert is_secondary_rate_limit(_http(429, message=SECONDARY))
    assert not is_secondary_rate_limit(_http(403, message="Resource not accessible by integration"))
    assert not is_secondary_rate_limit(_http(200, message=SECONDARY))


def test_secondary_limit_without_json_body_falls_back_to_text():
    response = _http(403)
    response.json.side_effect = ValueError("not json")
    response.text = SECONDARY
    assert is_secondary_rate_limit(response)


def test_secondary_limit_is_waited_out_with_backoff_and_resets_on_success():
    client = GitHubClient(token="x")
    with patch("time.sleep") as sleep:
        for _ in range(4):
            with pytest.raises(RateLimitError):
                client._check_rate_limit(_http(403, message=SECONDARY))
        assert [c.args[0] for c in sleep.call_args_list] == [60, 120, 240, 300]

        client._check_rate_limit(_http(200, {"X-RateLimit-Remaining": "20"}))
        with pytest.raises(RateLimitError):
            client._check_rate_limit(_http(403, message=SECONDARY))
        assert sleep.call_args_list[-1].args[0] == 60


def test_retry_after_wins_over_the_secondary_backoff():
    with patch("time.sleep") as sleep, pytest.raises(RateLimitError):
        GitHubClient(token="x")._check_rate_limit(
            _http(403, {"Retry-After": "7", "X-RateLimit-Remaining": "25"}, message=SECONDARY)
        )
    sleep.assert_called_once_with(7)


def test_a_permission_403_is_still_not_a_rate_limit():
    with patch("time.sleep") as sleep:
        GitHubClient(token="x")._check_rate_limit(_http(403, message="Must have admin rights"))
    sleep.assert_not_called()


def test_search_recovers_after_a_secondary_limit():
    """The production failure: the second call used to raise a plain 403."""
    client = GitHubClient(token="x")
    ok = _http(200, body={"items": [{"id": 1}]})
    ok.raise_for_status = MagicMock()
    limited = _http(403, message=SECONDARY)
    with patch.object(client._session, "get", side_effect=[limited, ok]) as get, patch(
        "time.sleep"
    ) as sleep:
        assert client.search_repositories("go") == {"items": [{"id": 1}]}
    assert get.call_count == 2
    sleep.assert_called_once_with(60)


# --- pacing ------------------------------------------------------------------

class _Clock:
    """time.monotonic and time.sleep on a fake clock."""

    def __init__(self, start=1000.0):
        self.now = start
        self.sleeps = []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def test_searches_are_spaced_by_the_configured_interval(monkeypatch):
    monkeypatch.setattr(settings, "github_search_min_interval_seconds", 5.0)
    clock = _Clock()
    client = GitHubClient(token="x")

    def slow_get(path, params=None):
        clock.now += 2  # the search itself takes 2 s
        return {"items": []}

    with patch.object(client, "_get", side_effect=slow_get), patch.object(
        github_client.time, "monotonic", clock.monotonic
    ), patch.object(github_client.time, "sleep", clock.sleep):
        client.search_repositories("python")  # first search: nothing to wait for
        client.search_issues("go", labels=["feature"])  # right after: waits 5 s
        clock.now += 3
        client.search_repositories("rust")  # 3 s already passed: waits 2 s
    assert clock.sleeps == [5.0, 2.0]


def test_pacing_is_shared_by_every_client_of_the_process(monkeypatch):
    monkeypatch.setattr(settings, "github_search_min_interval_seconds", 5.0)
    clock = _Clock()
    first, second = GitHubClient(token="x"), GitHubClient(token="x")
    with patch.object(github_client.time, "monotonic", clock.monotonic), patch.object(
        github_client.time, "sleep", clock.sleep
    ), patch.object(first, "_get", return_value={}), patch.object(second, "_get", return_value={}):
        first.search_repositories("python")
        second.search_repositories("python")
    assert clock.sleeps == [5.0]


def test_zero_interval_turns_pacing_off():
    client = GitHubClient(token="x")
    with patch.object(client, "_get", return_value={}), patch.object(
        github_client.time, "sleep"
    ) as sleep:
        client.search_repositories("python")
        client.search_repositories("go")
    sleep.assert_not_called()


def test_searches_from_two_threads_never_overlap():
    client_a, client_b = GitHubClient(token="x"), GitHubClient(token="x")
    active, overlaps = [0], []
    guard = threading.Lock()

    def fake_get(path, params=None):
        with guard:
            active[0] += 1
            overlaps.append(active[0])
        time.sleep(0.01)
        with guard:
            active[0] -= 1
        return {}

    def run(client):
        for _ in range(5):
            client.search_repositories("python")

    with patch.object(client_a, "_get", side_effect=fake_get), patch.object(
        client_b, "_get", side_effect=fake_get
    ):
        threads = [threading.Thread(target=run, args=(c,)) for c in (client_a, client_b)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    assert len(overlaps) == 10 and max(overlaps) == 1


# --- scheduler lock ----------------------------------------------------------

def test_github_jobs_never_run_at_the_same_time():
    from collector.scheduler import github_exclusive

    active, peak = [0], [0]
    guard = threading.Lock()
    started = threading.Event()

    def job():
        with guard:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        started.set()
        time.sleep(0.05)
        with guard:
            active[0] -= 1
        return "done"

    repos, signals = github_exclusive(job), github_exclusive(job)
    results = []
    first = threading.Thread(target=lambda: results.append(repos()))
    first.start()
    started.wait(1)
    second = threading.Thread(target=lambda: results.append(signals()))
    second.start()
    first.join()
    second.join()
    assert results == ["done", "done"] and peak[0] == 1


def test_github_lock_is_released_when_a_job_fails():
    from collector.scheduler import github_exclusive

    @github_exclusive
    def broken():
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        broken()
    assert github_exclusive(lambda: "ran")() == "ran"


def test_scheduled_github_jobs_go_through_the_lock():
    from collector import scheduler

    jobs = {}
    fake = MagicMock()
    fake.add_job.side_effect = lambda func, **kw: jobs.setdefault(kw["id"], func)
    with patch.object(scheduler, "BlockingScheduler", return_value=fake), patch.object(
        scheduler, "wait_for_migrations", return_value=True
    ), patch.object(scheduler, "mark_interrupted_runs"), patch.object(
        scheduler, "collect_repositories"
    ) as repos, patch.object(scheduler, "collect_signals_exclusive") as signals, patch.object(
        scheduler, "run_full_market_collection"
    ):
        scheduler.start()
    # Scheduled and startup runs both use the locked wrappers, never the raw jobs.
    assert jobs["full_collection"] is repos and jobs["full_signal_collection"] is signals
    repos.assert_called_once()
    signals.assert_called_once()
    assert scheduler.collect_repositories.__wrapped__ is scheduler.run_full_collection
    assert scheduler.collect_signals_exclusive.__wrapped__ is scheduler.run_full_signal_collection
