"""Per-project job log (JSONL) and local token totals."""
from __future__ import annotations

import json
import time
from pathlib import Path

from .jobs import ensure_workdir


def _log_path(root: Path) -> Path:
    return Path(root) / ".local-coder" / "log.jsonl"


def log_job(root: Path, record: dict) -> None:
    ensure_workdir(root)
    rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), **record}
    with _log_path(root).open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def summary(root: Path) -> dict:
    out = {"jobs": 0, "prompt_tokens": 0, "gen_tokens": 0}
    p = _log_path(root)
    if not p.is_file():
        return out
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        out["jobs"] += 1
        tok = rec.get("local_tokens") or {}
        out["prompt_tokens"] += int(tok.get("prompt", 0))
        out["gen_tokens"] += int(tok.get("gen", 0))
    return out
