import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ttl_cache import TTLCache  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_contains_does_not_refresh_recency():
    c = TTLCache(2, 100, Clock())
    c.put("a", 1); c.put("b", 2)
    assert "a" in c
    c.put("c", 3)
    assert "a" not in c and "b" in c


def test_expired_dropped_before_lru_eviction():
    clk = Clock()
    c = TTLCache(2, 10, clk)
    c.put("old", 1)
    clk.t = 5
    c.put("fresh", 2)
    clk.t = 11  # "old" expired, "fresh" alive
    c.put("new", 3)
    assert c.get("fresh") == 2 and c.get("new") == 3


def test_len_ignores_expired_without_access():
    clk = Clock()
    c = TTLCache(3, 10, clk)
    c.put("a", 1)
    clk.t = 5
    c.put("b", 2)
    clk.t = 12
    assert len(c) == 1


def test_overwrite_makes_most_recent():
    c = TTLCache(2, 100, Clock())
    c.put("a", 1); c.put("b", 2)
    c.put("a", 9)
    c.put("c", 3)
    assert "b" not in c and c.get("a") == 9


def test_none_value_distinguishable_with_default():
    c = TTLCache(1, 10, Clock())
    c.put("k", None)
    sentinel = object()
    assert c.get("k", sentinel) is None and "k" in c


def test_overwrite_at_capacity_does_not_evict():
    c = TTLCache(2, 100, Clock())
    c.put("a", 1); c.put("b", 2)
    c.put("b", 3)
    assert c.get("a") == 1 and c.get("b") == 3
