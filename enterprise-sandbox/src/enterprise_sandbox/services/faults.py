"""Seeded fault injection shared by the legacy services.

Each service reads a ``Faults`` profile: added latency, a rate limit (requests per window,
answered with HTTP 429 and Retry-After), random partial outages (HTTP 503), and schema
drift switches. Faults are deterministic for a given seed and request sequence, so an
episode replays exactly.
"""

from __future__ import annotations

import random
import threading
import time
from dataclasses import dataclass, field


@dataclass
class Faults:
    seed: int = 0
    latency_ms: int = 0
    rate_limit: int | None = None  # requests allowed per window
    window_s: float = 1.0
    outage_rate: float = 0.0
    drift: bool = False
    _rng: random.Random = field(init=False, repr=False)
    _hits: list[float] = field(default_factory=list, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    requests: int = 0

    def __post_init__(self) -> None:
        self._rng = random.Random(self.seed)

    def check(self) -> tuple[int, dict[str, str]] | None:
        """Return (status, headers) to fail this request with, or None to serve it."""
        with self._lock:
            self.requests += 1
            now = time.monotonic()
            if self.latency_ms:
                time.sleep(self.latency_ms / 1000)
            if self.rate_limit is not None:
                self._hits = [t for t in self._hits if now - t < self.window_s]
                if len(self._hits) >= self.rate_limit:
                    retry = max(0.0, self.window_s - (now - self._hits[0]))
                    return 429, {"Retry-After": f"{retry:.2f}"}
                self._hits.append(now)
            if self.outage_rate and self._rng.random() < self.outage_rate:
                return 503, {}
        return None
