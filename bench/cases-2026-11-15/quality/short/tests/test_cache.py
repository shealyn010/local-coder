import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ttl_cache import TTLCache  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_put_get():
    c = TTLCache(2, 10, Clock())
    c.put("a", 1)
    assert c.get("a") == 1 and c.get("x", "d") == "d"


def test_expiry():
    clk = Clock()
    c = TTLCache(2, 10, clk)
    c.put("a", 1)
    clk.t = 10
    assert c.get("a") is None and "a" not in c and len(c) == 0


def test_lru_eviction():
    c = TTLCache(2, 100, Clock())
    c.put("a", 1); c.put("b", 2)
    c.get("a")
    c.put("c", 3)
    assert "b" not in c and c.get("a") == 1 and c.get("c") == 3


def test_overwrite_resets_ttl():
    clk = Clock()
    c = TTLCache(2, 10, clk)
    c.put("a", 1)
    clk.t = 8
    c.put("a", 2)
    clk.t = 15
    assert c.get("a") == 2


@pytest.mark.parametrize("cap,ttl", [(0, 1), (-1, 1), (1, 0), (1, -5)])
def test_invalid_args(cap, ttl):
    with pytest.raises(ValueError):
        TTLCache(cap, ttl)


def test_clear():
    c = TTLCache(2, 10, Clock())
    c.put("a", 1)
    c.clear()
    assert len(c) == 0
