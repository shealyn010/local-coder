import time
from collections import OrderedDict
from typing import Any, Callable


class TTLCache:
    """A time-to-live cache with LRU eviction using an OrderedDict."""

    def __init__(self, capacity: int, ttl: float, clock: Callable[[], float] = time.monotonic) -> None:
        if capacity <= 0 or ttl <= 0:
            raise ValueError("capacity and ttl must be positive")
        self._capacity = capacity
        self._ttl = ttl
        self._clock = clock
        self._cache: OrderedDict[Any, Any] = OrderedDict()

    def put(self, key: Any, value: Any) -> None:
        """Insert or overwrite a key-value pair, resetting its TTL and recency."""
        current_time = self._clock()
        if key in self._cache:
            self._cache[key] = (value, current_time + self._ttl)
            self._cache.move_to_end(key)
        else:
            if len(self._cache) >= self._capacity:
                self._drop_expired()
                if len(self._cache) >= self._capacity:
                    self._cache.popitem(last=False)
            self._cache[key] = (value, current_time + self._ttl)

    def get(self, key: Any, default: Any = None) -> Any:
        """Retrieve a value by key, marking it as most-recently-used. Returns default if missing or expired."""
        if key not in self._cache:
            return default
        value, expiry = self._cache[key]
        if self._clock() >= expiry:
            del self._cache[key]
            return default
        self._cache.move_to_end(key)
        return value

    def __contains__(self, key: Any) -> bool:
        """Check if key exists and is not expired without changing recency."""
        if key not in self._cache:
            return False
        _, expiry = self._cache[key]
        return self._clock() < expiry

    def __len__(self) -> int:
        """Return the number of non-expired entries."""
        current_time = self._clock()
        return sum(1 for _, expiry in self._cache.values() if current_time < expiry)

    def clear(self) -> None:
        """Remove all entries from the cache."""
        self._cache.clear()

    def _drop_expired(self) -> None:
        """Remove all expired entries from the cache."""
        current_time = self._clock()
        expired_keys = [k for k, (_, exp) in self._cache.items() if current_time >= exp]
        for k in expired_keys:
            del self._cache[k]
