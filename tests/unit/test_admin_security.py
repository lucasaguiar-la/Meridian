import pytest
from fastapi import HTTPException
from starlette.requests import Request

from api import security
from api.security import RateLimiter, client_ip, get_limiter, require_admin
from config.settings import Settings, settings

TOKEN = "t" * 32


def _request(forwarded=None, client=("9.9.9.9", 1234)):
    headers = [(b"x-forwarded-for", forwarded.encode())] if forwarded is not None else []
    return Request({"type": "http", "headers": headers, "client": client})


@pytest.fixture(autouse=True)
def configured(monkeypatch):
    monkeypatch.setattr(settings, "admin_token", TOKEN)
    monkeypatch.setattr(settings, "admin_rate_limit", 3)
    monkeypatch.setattr(settings, "admin_rate_window_seconds", 600)
    monkeypatch.setattr(security, "_limiter", None)


def _call(token=TOKEN, ip="1.2.3.4"):
    return require_admin(_request(ip), x_admin_token=token)


# --- client IP ---------------------------------------------------------------

def test_the_last_forwarded_address_is_the_one_our_proxy_wrote():
    assert client_ip(_request("6.6.6.6, 7.7.7.7, 1.2.3.4")) == "1.2.3.4"
    assert client_ip(_request("1.2.3.4")) == "1.2.3.4"


def test_without_the_header_the_peer_address_is_used():
    assert client_ip(_request()) == "9.9.9.9"
    assert client_ip(_request("")) == "9.9.9.9"
    assert client_ip(_request(client=None)) == "unknown"


# --- limiter -----------------------------------------------------------------

class _Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_limiter_allows_the_limit_then_says_when_to_retry():
    clock = _Clock()
    limiter = RateLimiter(2, 60, clock=clock)
    assert limiter.hit("a") == 0 and limiter.hit("a") == 0
    clock.now += 10
    assert limiter.hit("a") == pytest.approx(50)
    clock.now += 50
    assert limiter.hit("a") == 0  # the first hit left the window


def test_limiter_counts_each_key_apart():
    limiter = RateLimiter(1, 60, clock=_Clock())
    assert limiter.hit("a") == 0 and limiter.hit("b") == 0
    assert limiter.hit("a") > 0


def test_limiter_forgets_idle_keys():
    clock = _Clock()
    limiter = RateLimiter(5, 60, clock=clock)
    for i in range(100):
        limiter.hit(f"ip{i}")
    clock.now += 61
    limiter.hit("fresh")
    assert list(limiter._hits) == ["fresh"]


def test_shared_limiter_follows_the_settings(monkeypatch):
    first = get_limiter()
    assert get_limiter() is first and first.limit == 3
    monkeypatch.setattr(settings, "admin_rate_limit", 7)
    assert get_limiter().limit == 7


# --- require_admin -----------------------------------------------------------

def test_without_a_configured_token_the_endpoint_is_disabled(monkeypatch):
    monkeypatch.setattr(settings, "admin_token", "")
    for sent in (None, "", "anything"):
        with pytest.raises(HTTPException) as caught:
            _call(sent)
        assert caught.value.status_code == 503


@pytest.mark.parametrize("sent", [None, "", "wrong", TOKEN + "x", "tóken-não-ascii"])
def test_a_wrong_or_missing_token_is_refused(sent):
    with pytest.raises(HTTPException) as caught:
        _call(sent)
    assert caught.value.status_code == 401


def test_the_right_token_passes():
    assert _call() is None


def test_requests_over_the_limit_are_refused_with_retry_after():
    for _ in range(3):
        _call()
    with pytest.raises(HTTPException) as caught:
        _call()
    assert caught.value.status_code == 429
    assert 1 <= int(caught.value.headers["Retry-After"]) <= 600


def test_wrong_tokens_count_toward_the_limit():
    for _ in range(3):
        with pytest.raises(HTTPException) as caught:
            _call("wrong")
        assert caught.value.status_code == 401
    with pytest.raises(HTTPException) as caught:
        _call(TOKEN)  # even the right token waits: guessing is what is being limited
    assert caught.value.status_code == 429


def test_each_ip_has_its_own_budget():
    for _ in range(3):
        _call(ip="1.1.1.1")
    assert _call(ip="2.2.2.2") is None


# --- settings ----------------------------------------------------------------

def test_a_short_admin_token_is_refused_at_startup():
    with pytest.raises(ValueError, match="at least 24"):
        Settings(_env_file=None, admin_token="short")
    assert Settings(_env_file=None, admin_token="x" * 24).admin_token == "x" * 24
    assert Settings(_env_file=None).admin_token == ""
