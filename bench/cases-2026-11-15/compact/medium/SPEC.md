# Rate limiting module (ratelimit.py)

Create `ratelimit.py`. Standard library only. Type hints everywhere. Every limiter is thread-safe
(guard state with a `threading.Lock`). Time comes from an injected `clock: Callable[[], float]`
(default `time.monotonic`). Limits are tracked independently per `key`.

## Interface
`class RateLimiter(ABC)` with abstract methods:
- `allow(key: str, cost: int = 1) -> bool` — consume `cost` units if possible and return True; otherwise consume nothing and return False. `cost < 1` → `ValueError`.
- `retry_after(key: str, cost: int = 1) -> float` — seconds until `allow(key, cost)` would succeed (0.0 if it would succeed now). Does not consume.

## Implementations
`TokenBucket(rate: float, capacity: int, clock=...)` — bucket per key starts full (`capacity` tokens),
refills continuously at `rate` tokens/second up to `capacity`. `rate <= 0` or `capacity < 1` → `ValueError`.
A `cost` greater than `capacity` can never succeed: `allow` returns False and `retry_after` returns `math.inf`.

`SlidingWindowLog(limit: int, window: float, clock=...)` — per key, keeps timestamps of accepted units;
a request is allowed if (units accepted in the last `window` seconds) + cost <= limit. A unit accepted at time t
stops counting at `t + window` (i.e. when `now >= t + window`). `limit < 1` or `window <= 0` → `ValueError`.
`cost > limit` → `allow` False, `retry_after` inf.

## Registry and config
`class RateLimiterRegistry`:
- `register(name: str, limiter: RateLimiter) -> None` — duplicate name → `ValueError`.
- `get(name: str) -> RateLimiter` — unknown → `KeyError` whose message contains the name.
- `names() -> list[str]` sorted.

`build_registry(config: dict, clock=time.monotonic) -> RateLimiterRegistry`, config like
`{"api": {"type": "token_bucket", "rate": 5, "capacity": 10}, "login": {"type": "sliding_window", "limit": 3, "window": 60}}`.
Unknown `type` → `ValueError` whose message lists the valid types (`sliding_window`, `token_bucket`).
Missing or extra parameters → `ValueError` naming the limiter.
New limiter types must be addable without editing `build_registry` (use a mapping from type name to class).
