"""In-process sliding-window rate limiter.

State lives in the memory of one worker process: it is lost on restart and not
shared between workers (there is no Redis in the stack). It is a basic
protection against brute force and abuse, not a distributed quota.
"""

import json
import math
import threading
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Literal

from fastapi import Request

from app.core.config import settings
from app.core.errors import AppError

# Sweep the whole table every this many hits so abandoned keys cannot pile up
_PURGE_EVERY = 256


@dataclass
class _Entry:
    window: float
    hits: deque[float] = field(default_factory=deque)


class SlidingWindowLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self._entries: dict[str, _Entry] = {}
        self._lock = threading.Lock()
        self._calls = 0

    def reset(self) -> None:
        with self._lock:
            self._entries.clear()
            self._calls = 0

    def __len__(self) -> int:
        return len(self._entries)

    def hit(self, key: str, limit: int, window: float) -> float | None:
        """Record a hit. Returns None if allowed, else the seconds until a slot frees.

        Rejected hits are not recorded, so hammering the endpoint does not
        extend the lockout.
        """
        with self._lock:
            now = self.clock()
            self._calls += 1
            if self._calls % _PURGE_EVERY == 0:
                self._purge(now)
            entry = self._entries.get(key)
            if entry is None:
                entry = self._entries[key] = _Entry(window)
            entry.window = window
            self._drop_old(entry, now)
            if len(entry.hits) >= limit:
                return max(entry.hits[0] + window - now, 0.0)
            entry.hits.append(now)
            return None

    @staticmethod
    def _drop_old(entry: _Entry, now: float) -> None:
        while entry.hits and entry.hits[0] <= now - entry.window:
            entry.hits.popleft()

    def _purge(self, now: float) -> None:
        for key in list(self._entries):
            entry = self._entries[key]
            self._drop_old(entry, now)
            if not entry.hits:
                del self._entries[key]


limiter = SlidingWindowLimiter()


def client_ip(request: Request) -> str:
    """The caller's IP. X-Forwarded-For is only believed behind a trusted proxy."""
    if settings.trust_proxy_headers:
        forwarded = request.headers.get("x-forwarded-for", "")
        first = forwarded.split(",")[0].strip()
        if first:
            return first
    return request.client.host if request.client else "unknown"


def too_many_requests(retry_after: float) -> AppError:
    return AppError(
        429,
        "RATE_LIMITED",
        "Too many requests. Please try again later.",
        headers={"Retry-After": str(max(math.ceil(retry_after), 1))},
    )


def allow(key: str, limit: int, window: float) -> bool:
    """Record a hit under a custom key. False if the limit is exceeded.

    For callers that must not answer 429 (e.g. forgot-password per email).
    Always True when rate limiting is switched off.
    """
    if not settings.rate_limit_enabled:
        return True
    return limiter.hit(key, limit, window) is None


async def _email_from_body(request: Request) -> str | None:
    try:
        data = json.loads(await request.body())
    except ValueError:
        return None
    email = data.get("email") if isinstance(data, dict) else None
    return email.strip().lower() if isinstance(email, str) and email.strip() else None


def rate_limit(
    name: str,
    limit: int,
    window_seconds: int,
    key: Literal["ip", "ip+email"] = "ip",
) -> Callable[[Request], Awaitable[None]]:
    """FastAPI dependency: at most `limit` calls per `window_seconds` per key.

    key="ip+email" counts per (IP, email from the JSON body); a body without
    an email falls back to the IP alone (validation then rejects it anyway).
    """

    async def dependency(request: Request) -> None:
        if not settings.rate_limit_enabled:
            return
        subject = client_ip(request)
        if key == "ip+email":
            email = await _email_from_body(request)
            if email is not None:
                subject = f"{subject}|{email}"
        retry_after = limiter.hit(f"{name}:{subject}", limit, window_seconds)
        if retry_after is not None:
            raise too_many_requests(retry_after)

    return dependency
