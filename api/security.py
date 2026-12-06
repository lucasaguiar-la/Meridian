"""Protection for the endpoints that spend GitHub quota.

`require_admin` is one dependency that answers 503 when no `ADMIN_TOKEN` is
configured, limits the requests per client IP (wrong tokens included, so
guessing the token is limited too) and checks the `X-Admin-Token` header.
Protecting a route is one line:

    @router.post("/x", dependencies=[Depends(require_admin)])

Client IP: the API runs behind the frontend's nginx, which overwrites
`X-Forwarded-For` with the address it saw. The last value of the header is the
one a proxy of ours wrote; earlier ones may have come from the client. Someone
who reaches the API port directly, without nginx, can forge the header and
escape the per-IP limit; the token is the real barrier, hence its minimum length.
"""
import hmac
import math
import threading
import time
from collections import deque
from typing import Callable, Optional

from fastapi import Header, HTTPException, Request

from config.settings import settings


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    last = forwarded.split(",")[-1].strip()
    if last:
        return last
    return request.client.host if request.client else "unknown"


class RateLimiter:
    """Sliding window in memory: at most `limit` hits per key in `window` seconds.

    The state is per process, which is enough while the API runs a single worker.
    """

    def __init__(self, limit: int, window: float, clock: Callable[[], float] = time.monotonic):
        self.limit = limit
        self.window = window
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._last_sweep = clock()

    def hit(self, key: str) -> float:
        """Record an attempt. Returns 0 if allowed, else the seconds until it would be."""
        with self._lock:
            now = self._clock()
            self._sweep(now)
            hits = self._hits.setdefault(key, deque())
            while hits and now - hits[0] >= self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                return self.window - (now - hits[0])
            hits.append(now)
            return 0.0

    def _sweep(self, now: float) -> None:
        """Forget keys with no hit inside the window, so the dict can't grow forever."""
        if now - self._last_sweep < self.window:
            return
        self._last_sweep = now
        for key in [k for k, h in self._hits.items() if not h or now - h[-1] >= self.window]:
            del self._hits[key]


_limiter: Optional[RateLimiter] = None


def get_limiter() -> RateLimiter:
    """The shared limiter, rebuilt if the settings changed."""
    global _limiter
    wanted = (settings.admin_rate_limit, settings.admin_rate_window_seconds)
    if _limiter is None or (_limiter.limit, _limiter.window) != wanted:
        _limiter = RateLimiter(*wanted)
    return _limiter


def require_admin(request: Request, x_admin_token: Optional[str] = Header(None)) -> None:
    if not settings.admin_token:
        raise HTTPException(503, "Admin endpoints are disabled: set ADMIN_TOKEN to enable them.")
    wait = get_limiter().hit(client_ip(request))
    if wait > 0:
        raise HTTPException(
            429, "Too many requests.", headers={"Retry-After": str(max(math.ceil(wait), 1))}
        )
    # Bytes: compare_digest rejects non-ASCII str, and a header can carry any text.
    if not hmac.compare_digest((x_admin_token or "").encode(), settings.admin_token.encode()):
        raise HTTPException(401, "Invalid or missing admin token.")
