import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ratelimit import RateLimiterRegistry, SlidingWindowLog, TokenBucket, build_registry  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_token_bucket_burst_then_refill():
    clk = Clock()
    tb = TokenBucket(rate=2, capacity=3, clock=clk)
    assert [tb.allow("u") for _ in range(4)] == [True, True, True, False]
    assert tb.retry_after("u") == pytest.approx(0.5)
    clk.t = 0.5
    assert tb.allow("u") and not tb.allow("u")


def test_token_bucket_keys_independent():
    tb = TokenBucket(1, 1, Clock())
    assert tb.allow("a") and tb.allow("b") and not tb.allow("a")


def test_sliding_window():
    clk = Clock()
    sw = SlidingWindowLog(limit=2, window=10, clock=clk)
    assert sw.allow("k") and sw.allow("k") and not sw.allow("k")
    assert sw.retry_after("k") == pytest.approx(10)
    clk.t = 10
    assert sw.allow("k")


def test_cost():
    tb = TokenBucket(1, 5, Clock())
    assert tb.allow("k", cost=4) and not tb.allow("k", cost=2) and tb.allow("k", cost=1)
    with pytest.raises(ValueError):
        tb.allow("k", cost=0)


def test_registry():
    reg = RateLimiterRegistry()
    reg.register("a", TokenBucket(1, 1))
    with pytest.raises(ValueError):
        reg.register("a", TokenBucket(1, 1))
    with pytest.raises(KeyError, match="nope"):
        reg.get("nope")
    assert reg.names() == ["a"]


def test_build_registry():
    reg = build_registry({"api": {"type": "token_bucket", "rate": 5, "capacity": 10},
                          "login": {"type": "sliding_window", "limit": 3, "window": 60}}, clock=Clock())
    assert isinstance(reg.get("api"), TokenBucket) and isinstance(reg.get("login"), SlidingWindowLog)


def test_build_registry_unknown_type():
    with pytest.raises(ValueError, match="token_bucket"):
        build_registry({"x": {"type": "leaky"}})
