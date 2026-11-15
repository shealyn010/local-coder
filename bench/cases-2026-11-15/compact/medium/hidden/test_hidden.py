import math
import os
import sys
import threading

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ratelimit  # noqa: E402
from ratelimit import RateLimiter, SlidingWindowLog, TokenBucket, build_registry  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_abstract_base():
    with pytest.raises(TypeError):
        RateLimiter()
    assert issubclass(TokenBucket, RateLimiter) and issubclass(SlidingWindowLog, RateLimiter)


def test_refill_capped_at_capacity():
    clk = Clock()
    tb = TokenBucket(10, 2, clk)
    tb.allow("k"); tb.allow("k")
    clk.t = 100
    assert tb.allow("k") and tb.allow("k") and not tb.allow("k")


def test_cost_over_capacity_never():
    tb = TokenBucket(1, 3, Clock())
    sw = SlidingWindowLog(3, 10, Clock())
    assert not tb.allow("k", 4) and tb.retry_after("k", 4) == math.inf
    assert not sw.allow("k", 4) and sw.retry_after("k", 4) == math.inf
    assert tb.allow("k", 3)  # failed attempt consumed nothing


def test_retry_after_zero_when_allowed_and_not_consuming():
    tb = TokenBucket(1, 1, Clock())
    assert tb.retry_after("k") == 0.0 and tb.allow("k")


def test_sliding_window_retry_with_cost():
    clk = Clock()
    sw = SlidingWindowLog(3, 10, clk)
    sw.allow("k"); clk.t = 2; sw.allow("k"); clk.t = 4; sw.allow("k")
    clk.t = 5
    assert sw.retry_after("k", 2) == pytest.approx(7)  # need units from t=0 and t=2 to expire -> t=12


def test_invalid_params():
    for bad in [lambda: TokenBucket(0, 1), lambda: TokenBucket(1, 0), lambda: SlidingWindowLog(0, 1),
                lambda: SlidingWindowLog(1, 0)]:
        with pytest.raises(ValueError):
            bad()


def test_config_missing_and_extra_params_named():
    with pytest.raises(ValueError, match="api"):
        build_registry({"api": {"type": "token_bucket", "rate": 5}})
    with pytest.raises(ValueError, match="api"):
        build_registry({"api": {"type": "token_bucket", "rate": 5, "capacity": 1, "burst": 3}})


def test_thread_safety():
    tb = TokenBucket(0.0001, 1000, Clock())
    ok = []
    def worker():
        for _ in range(250):
            ok.append(tb.allow("k"))
    ts = [threading.Thread(target=worker) for _ in range(8)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert sum(ok) == 1000


def test_extensible_type_mapping():
    mapping = next(v for v in vars(ratelimit).values()
                   if isinstance(v, dict) and set(v) >= {"token_bucket", "sliding_window"})
    assert mapping["token_bucket"] is TokenBucket
