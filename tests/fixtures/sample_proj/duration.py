import re

_UNITS = {"d": 86400, "h": 3600, "m": 60, "s": 1}


def parse_duration(text):
    s = text.strip()
    if s.isdigit():
        return int(s)
    pieces = re.findall(r"(\d+)([dhms])", s)
    if not pieces:
        raise ValueError(text)
    return sum(int(n) * _UNITS[u] for n, u in pieces)
