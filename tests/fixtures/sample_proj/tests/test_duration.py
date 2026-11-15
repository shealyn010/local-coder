import importlib
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
parse_duration = importlib.import_module("duration").parse_duration


@pytest.mark.parametrize(
    "text,expected",
    [
        ("90", 90),
        ("0", 0),
        ("1h30m", 5400),
        ("2d", 172800),
        ("1d2h3m4s", 93784),
        ("1H 30M", 5400),
        ("  45s  ", 45),
        ("10m 5s", 605),
    ],
)
def test_valid(text, expected):
    assert parse_duration(text) == expected


@pytest.mark.parametrize(
    "text",
    ["", "   ", "abc", "1x", "30m1h", "1h1h", "-5m", "1.5h", "h", "5 m"],
)
def test_invalid(text):
    with pytest.raises(ValueError):
        parse_duration(text)
