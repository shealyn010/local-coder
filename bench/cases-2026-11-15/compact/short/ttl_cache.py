import time
from collections import OrderedDict
from typing import Any, Callable


class TTLCache:
    """A time-to-live cache with LRU eviction and O(1) average operations."""

    def __init__(self, capacity: int, ttl: float, clock: Callable[[], float] = time.monotonic) -> None:
        """Initialize the TTLCache.
        
        Args:
            capacity: Maximum number of entries. Must be > 0.
            ttl: Time-to-live in seconds. Must be > 0.
            clock: Callable returning current time. Defaults to time.monotonic.
            
        Raises:
            ValueError: If capacity or ttl is not positive.
        """
        if capacity <= 0 or ttl <= 0:
            raise ValueError("capacity and ttl must be positive")
        self._capacity = capacity
        self._ttl = ttl
        self._clock = clock
        self._cache: OrderedDict[Any, tuple[Any, float]] = OrderedDict()

    def put(self, key: Any, value: Any) -> None:
        """Insert or overwrite a key-value pair.
        
        Resets expiry on overwrite. Evicts expired entries and LRU if at capacity.
        """
        now = self._clock()
        expiry = now + self._ttl

        if key in self._cache:
            self._cache[key] = (value, expiry)
            self._cache.move_to_end(key)
        else:
            self._drop_expired(now)
            if len(self._cache) >= self._capacity:
                self._cache.popitem(last=False)
            self._cache[key] = (value, expiry)

    def get(self, key: Any, default: Any = None) -> Any:
        """Retrieve a value, marking it as most-recently-used if found and not expired.
        
        Expired entries are removed. Returns default if key is missing or expired.
        """
        now = self._clock()
        if key in self._cache:
            value, expiry = self._cache[key]
            if now >= expiry:
                del self._cache[key]
                return default
            self._cache.move_to_end(key)
            return value
        return default

    def __contains__(self, key: Any) -> bool:
        """Check if a non-expired key exists. Does not change recency."""
        if key in self._cache:
            _, expiry = self._cache[key]
            return self._clock() < expiry
        return False

    def __len__(self) -> int:
        """Return the number of non-expired entries."""
        now = self._clock()
        return sum(1 for _, expiry in self._cache.values() if now < expiry)

    def clear(self) -> None:
        """Remove all entries from the cache."""
        self._cache.clear()

    def _drop_expired(self, now: float) -> None:
        """Remove all expired entries from the cache."""
        expired_keys = [k for k, (_, exp) in self._cache.items() if now >= exp]
        for k in expired_keys:
            del self._cache[k]
