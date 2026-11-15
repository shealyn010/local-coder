"""Rate limiting module with token bucket and sliding window log implementations."""

import math
import threading
import time
from collections import deque
from abc import ABC
from typing import Callable, Dict, List


class RateLimiter(ABC):
    """Abstract base class for rate limiters."""

    def allow(self, key: str, cost: int = 1) -> bool:
        """Consume `cost` units if possible and return True; otherwise consume nothing and return False."""
        ...

    def retry_after(self, key: str, cost: int = 1) -> float:
        """Return seconds until `allow(key, cost)` would succeed (0.0 if it would succeed now). Does not consume."""
        ...


class TokenBucket(RateLimiter):
    """Token bucket rate limiter. Starts full, refills continuously at `rate` tokens/sec up to `capacity`."""

    def __init__(
        self,
        rate: float,
        capacity: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if rate <= 0:
            raise ValueError("rate must be > 0")
        if capacity < 1:
            raise ValueError("capacity must be >= 1")
        self.rate = rate
        self.capacity = capacity
        self.clock = clock
        self._lock = threading.Lock()
        self._buckets: Dict[str, Dict[str, float]] = {}

    def allow(self, key: str, cost: int = 1) -> bool:
        if cost < 1:
            raise ValueError("cost must be >= 1")
        with self._lock:
            now = self.clock()
            if key not in self._buckets:
                self._buckets[key] = {"tokens": float(self.capacity), "last": now}

            bucket = self._buckets[key]
            elapsed = now - bucket["last"]
            bucket["tokens"] = min(self.capacity, bucket["tokens"] + elapsed * self.rate)
            bucket["last"] = now

            if bucket["tokens"] >= cost:
                bucket["tokens"] -= cost
                return True
            return False

    def retry_after(self, key: str, cost: int = 1) -> float:
        if cost < 1:
            raise ValueError("cost must be >= 1")
        with self._lock:
            if cost > self.capacity:
                return math.inf
            now = self.clock()
            if key not in self._buckets:
                return 0.0

            bucket = self._buckets[key]
            elapsed = now - bucket["last"]
            tokens = min(self.capacity, bucket["tokens"] + elapsed * self.rate)

            if tokens >= cost:
                return 0.0
            needed = cost - tokens
            return needed / self.rate


class SlidingWindowLog(RateLimiter):
    """Sliding window log rate limiter. Tracks timestamps of accepted units."""

    def __init__(
        self,
        limit: int,
        window: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if limit < 1:
            raise ValueError("limit must be >= 1")
        if window <= 0:
            raise ValueError("window must be > 0")
        self.limit = limit
        self.window = window
        self.clock = clock
        self._lock = threading.Lock()
        self._logs: Dict[str, deque] = {}

    def allow(self, key: str, cost: int = 1) -> bool:
        if cost < 1:
            raise ValueError("cost must be >= 1")
        with self._lock:
            now = self.clock()
            cutoff = now - self.window

            if key not in self._logs:
                self._logs[key] = deque()

            logs = self._logs[key]
            while logs and logs[0] <= cutoff:
                logs.popleft()

            if len(logs) + cost <= self.limit:
                logs.extend([now] * cost)
                return True
            return False

    def retry_after(self, key: str, cost: int = 1) -> float:
        if cost < 1:
            raise ValueError("cost must be >= 1")
        with self._lock:
            if cost > self.limit:
                return math.inf
            now = self.clock()
            cutoff = now - self.window

            logs = self._logs.get(key, deque())
            valid_logs = [t for t in logs if t > cutoff]

            if len(valid_logs) + cost <= self.limit:
                return 0.0

            needed = len(valid_logs) + cost - self.limit
            # valid_logs is sorted by insertion order
            target_t = valid_logs[needed - 1]
            return target_t + self.window - now


class RateLimiterRegistry:
    """Registry for named rate limiters."""

    def __init__(self) -> None:
        self._limiters: Dict[str, RateLimiter] = {}
        self._lock = threading.Lock()

    def register(self, name: str, limiter: RateLimiter) -> None:
        with self._lock:
            if name in self._limiters:
                raise ValueError(f"Limiter '{name}' is already registered.")
            self._limiters[name] = limiter

    def get(self, name: str) -> RateLimiter:
        with self._lock:
            if name not in self._limiters:
                raise KeyError(f"No limiter found with name '{name}'")
            return self._limiters[name]

    def names(self) -> List[str]:
        with self._lock:
            return sorted(self._limiters.keys())


# Mapping from type name to class. Extend this dict to add new limiter types without editing build_registry.
_LIMITER_TYPES: Dict[str, type] = {
    "token_bucket": TokenBucket,
    "sliding_window": SlidingWindowLog,
}


def build_registry(
    config: Dict[str, Dict],
    clock: Callable[[], float] = time.monotonic,
) -> RateLimiterRegistry:
    """Build a RateLimiterRegistry from a configuration dictionary."""
    reg = RateLimiterRegistry()

    expected_params: Dict[str, set] = {
        "token_bucket": {"rate", "capacity"},
        "sliding_window": {"limit", "window"},
    }

    for name, cfg in config.items():
        ltype = cfg.get("type")
        if ltype not in _LIMITER_TYPES:
            valid = ", ".join(sorted(_LIMITER_TYPES.keys()))
            raise ValueError(f"Unknown limiter type '{ltype}'. Valid types: {valid}")

        LimiterClass = _LIMITER_TYPES[ltype]
        params = set(cfg.keys())
        missing = expected_params[ltype] - params
        extra = params - expected_params[ltype] - {"type"}

        if missing or extra:
            parts = []
            if missing:
                parts.append(f"missing: {missing}")
            if extra:
                parts.append(f"extra: {extra}")
            raise ValueError(f"Limiter '{name}' has invalid parameters ({', '.join(parts)})")

        limiter = LimiterClass(
            **{k: cfg[k] for k in expected_params[ltype]},
            clock=clock,
        )
        reg.register(name, limiter)

    return reg
