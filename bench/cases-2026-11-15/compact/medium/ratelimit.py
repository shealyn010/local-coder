import math
import time
import threading
import inspect
from abc import ABC, abstractmethod
from typing import Callable


class RateLimiter(ABC):
    """Abstract base class for rate limiters."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.clock = clock
        self._lock = threading.Lock()

    @abstractmethod
    def allow(self, key: str, cost: int = 1) -> bool:
        """Consume `cost` units if possible and return True; otherwise consume nothing and return False."""
        ...

    @abstractmethod
    def retry_after(self, key: str, cost: int = 1) -> float:
        """Seconds until `allow(key, cost)` would succeed (0.0 if it would succeed now). Does not consume."""
        ...


class TokenBucket(RateLimiter):
    """Token bucket rate limiter."""

    def __init__(self, rate: float, capacity: int, clock: Callable[[], float] = time.monotonic):
        if rate <= 0 or capacity < 1:
            raise ValueError("rate must be > 0 and capacity must be >= 1")
        super().__init__(clock)
        self.rate = rate
        self.capacity = capacity
        self._buckets: dict[str, tuple[float, float]] = {}

    def allow(self, key: str, cost: int = 1) -> bool:
        if cost < 1:
            raise ValueError("cost must be >= 1")
        if cost > self.capacity:
            return False
        with self._lock:
            now = self.clock()
            if key not in self._buckets:
                tokens = float(self.capacity)
                last_refill = now
            else:
                tokens, last_refill = self._buckets[key]
                elapsed = now - last_refill
                tokens = min(self.capacity, tokens + elapsed * self.rate)

            if tokens >= cost:
                tokens -= cost
                self._buckets[key] = (tokens, now)
                return True
            else:
                self._buckets[key] = (tokens, now)
                return False

    def retry_after(self, key: str, cost: int = 1) -> float:
        if cost < 1:
            raise ValueError("cost must be >= 1")
        if cost > self.capacity:
            return math.inf
        with self._lock:
            now = self.clock()
            if key not in self._buckets:
                return 0.0
            tokens, last_refill = self._buckets[key]
            elapsed = now - last_refill
            tokens = min(self.capacity, tokens + elapsed * self.rate)
            if tokens >= cost:
                return 0.0
            return (cost - tokens) / self.rate


class SlidingWindowLog(RateLimiter):
    """Sliding window log rate limiter."""

    def __init__(self, limit: int, window: float, clock: Callable[[], float] = time.monotonic):
        if limit < 1 or window <= 0:
            raise ValueError("limit must be >= 1 and window must be > 0")
        super().__init__(clock)
        self.limit = limit
        self.window = window
        self._logs: dict[str, list[float]] = {}

    def allow(self, key: str, cost: int = 1) -> bool:
        if cost < 1:
            raise ValueError("cost must be >= 1")
        if cost > self.limit:
            return False
        with self._lock:
            now = self.clock()
            cutoff = now - self.window
            if key not in self._logs:
                self._logs[key] = []

            # Remove expired entries
            self._logs[key] = [t for t in self._logs[key] if t > cutoff]

            if len(self._logs[key]) + cost <= self.limit:
                self._logs[key].extend([now] * cost)
                return True
            return False

    def retry_after(self, key: str, cost: int = 1) -> float:
        if cost < 1:
            raise ValueError("cost must be >= 1")
        if cost > self.limit:
            return math.inf
        with self._lock:
            now = self.clock()
            cutoff = now - self.window
            if key not in self._logs or not self._logs[key]:
                return 0.0

            # Filter valid logs
            valid_logs = [t for t in self._logs[key] if t > cutoff]
            current_count = len(valid_logs)

            if current_count + cost <= self.limit:
                return 0.0

            needed = current_count + cost - self.limit
            # We need the `needed`-th oldest valid timestamp to expire
            oldest_valid = valid_logs[needed - 1]
            return oldest_valid + self.window - now


class RateLimiterRegistry:
    """Registry for rate limiters."""

    def __init__(self):
        self._limiters: dict[str, RateLimiter] = {}

    def register(self, name: str, limiter: RateLimiter) -> None:
        if name in self._limiters:
            raise ValueError(f"Limiter '{name}' already registered.")
        self._limiters[name] = limiter

    def get(self, name: str) -> RateLimiter:
        if name not in self._limiters:
            raise KeyError(f"Unknown limiter: {name}")
        return self._limiters[name]

    def names(self) -> list[str]:
        return sorted(self._limiters.keys())


def build_registry(config: dict, clock: Callable[[], float] = time.monotonic) -> RateLimiterRegistry:
    """Build a RateLimiterRegistry from a configuration dictionary."""
    registry = RateLimiterRegistry()
    valid_types = {"token_bucket": TokenBucket, "sliding_window": SlidingWindowLog}

    for name, cfg in config.items():
        lim_type = cfg.get("type")
        if lim_type not in valid_types:
            raise ValueError(
                f"Unknown limiter type '{lim_type}'. Valid types: {', '.join(valid_types.keys())}"
            )

        LimClass = valid_types[lim_type]
        sig = inspect.signature(LimClass.__init__)
        config_keys = {k for k in cfg.keys() if k != "type"}
        sig_keys = {p.name for p in sig.parameters.values()}

        extra_keys = config_keys - sig_keys
        if extra_keys:
            raise ValueError(f"Extra parameters {extra_keys} for limiter '{name}'.")

        required_keys = {
            p.name
            for p in sig.parameters.values()
            if p.default is inspect.Parameter.empty and p.name != "self"
        }
        missing_keys = required_keys - config_keys
        if missing_keys:
            raise ValueError(f"Missing parameters {missing_keys} for limiter '{name}'.")

        kwargs = {k: v for k, v in cfg.items() if k != "type"}
        kwargs["clock"] = clock
        registry.register(name, LimClass(**kwargs))

    return registry
