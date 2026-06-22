"""Simple per-source synchronous rate limiter.

Stage 1 keeps rate limiting intentionally small and dependency-free. Later stages
can replace this with a richer async limiter without changing source adapters.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from threading import Lock
from typing import Any


@dataclass
class RateLimiter:
    """Conservative per-source rate limiter.

    Policies accept either:
    - ``min_seconds_between_requests``
    - ``requests_per_second``
    """

    policies: dict[str, dict[str, Any]]
    _last_request_at: dict[str, float] = field(default_factory=dict)
    _lock: Lock = field(default_factory=Lock)

    def wait(self, source: str) -> None:
        policy = self.policies.get(source, {})
        min_interval = float(policy.get("min_seconds_between_requests", 0.0) or 0.0)
        rps = policy.get("requests_per_second")
        if rps:
            min_interval = max(min_interval, 1.0 / float(rps))

        if min_interval <= 0:
            return

        with self._lock:
            now = time.monotonic()
            last = self._last_request_at.get(source)
            if last is not None:
                elapsed = now - last
                if elapsed < min_interval:
                    time.sleep(min_interval - elapsed)
            self._last_request_at[source] = time.monotonic()
