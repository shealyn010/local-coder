# TTLCache (ttl_cache.py)

Create `ttl_cache.py` with class `TTLCache`.

- `TTLCache(capacity: int, ttl: float, clock: Callable[[], float] = time.monotonic)`
  - `capacity <= 0` or `ttl <= 0` → `ValueError`
- `put(key, value) -> None`: insert or overwrite. Overwriting resets the entry's expiry to `clock() + ttl`
  and makes it most-recently-used. If inserting a NEW key would exceed capacity, first drop expired entries;
  if still full, evict the least-recently-used entry.
- `get(key, default=None)`: return the value if present and not expired (an entry expires when `clock() >= expiry`),
  and mark it most-recently-used. Expired entries are removed and `default` is returned.
- `__contains__(key) -> bool`: True only for present, non-expired keys. Does NOT change recency.
- `__len__() -> int`: number of non-expired entries.
- `clear() -> None`.
- Standard library only. Type hints on all public methods. O(1) average for get/put
  (use `collections.OrderedDict`).
