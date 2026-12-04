"""Polite HTTP: a shared >= 2 s rate limiter and a fetch helper."""

from __future__ import annotations

import time
import urllib.request
from typing import Callable

MIN_INTERVAL_SECONDS = 2.0
USER_AGENT = "polyglot-reader-pipeline/0.1 (+personal language-learning reader)"


class RateLimiter:
    def __init__(
        self,
        min_interval: float = MIN_INTERVAL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        if min_interval < MIN_INTERVAL_SECONDS:
            raise ValueError(f"min_interval must be >= {MIN_INTERVAL_SECONDS}s")
        self.min_interval = min_interval
        self._clock = clock
        self._sleep = sleeper
        self._last: float | None = None

    def wait(self) -> float:
        """Block until the next request is allowed; return seconds slept."""
        slept = 0.0
        if self._last is not None:
            elapsed = self._clock() - self._last
            if elapsed < self.min_interval:
                slept = self.min_interval - elapsed
                self._sleep(slept)
        self._last = self._clock()
        return slept


DEFAULT_LIMITER = RateLimiter()


def fetch_bytes(
    url: str,
    limiter: RateLimiter | None = None,
    timeout: float = 20.0,
    user_agent: str | None = None,
) -> bytes:
    (limiter or DEFAULT_LIMITER).wait()
    req = urllib.request.Request(url, headers={"User-Agent": user_agent or USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - http(s) only
        return resp.read()
