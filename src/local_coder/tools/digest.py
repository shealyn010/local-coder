"""local_digest: compress command output into a short failure list."""
from __future__ import annotations

from pathlib import Path

from ..config import Config
from ..llm import estimate_tokens
from ..proc import run_cmd

DIGEST_SCHEMA = {
    "type": "object",
    "properties": {
        "ok": {"type": "boolean"},
        "failures": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"id": {"type": "string"}, "reason": {"type": "string"}, "location": {"type": "string"}},
                "required": ["id", "reason", "location"],
            },
        },
        "summary": {"type": "string"},
    },
    "required": ["ok", "failures", "summary"],
}

SYSTEM = (
    "You condense command output (test runs, builds, linters) for a reviewer who will not read the log. "
    "List every distinct failure with its exact identifier (e.g. pytest node id), a reason of at most 15 words, "
    "and the file:line location if shown. `ok` is true only if nothing failed. `summary` is one sentence. Reply in JSON."
)


def fit_budget(text: str, budget_tokens: int) -> str:
    max_chars = budget_tokens * 3
    if len(text) <= max_chars:
        return text
    head = int(max_chars * 0.2)
    tail = max_chars - head
    return text[:head] + f"\n...[{len(text) - max_chars} characters truncated]...\n" + text[-tail:]


def digest(client, cfg: Config, root: Path, cmd: str | None = None, text: str | None = None,
           focus: str | None = None) -> dict:
    if not cmd and text is None:
        return {"error": "give either cmd or text"}
    exit_code, timed_out = None, False
    if cmd:
        r = run_cmd(cmd, Path(root), cfg.cmd_timeout_s)
        text, exit_code, timed_out = r.output, r.exit_code, r.timed_out
    out = {"exit_code": exit_code, "timed_out": timed_out}
    if estimate_tokens(text) < cfg.digest_passthrough_tokens:
        return {**out, "passthrough": True, "result": text}
    body = fit_budget(text, max(100, cfg.input_budget_tokens - 500))
    user = (f"Focus: {focus}\n\n" if focus else "") + f"Exit code: {exit_code}\n\nOutput:\n```\n{body}\n```"
    data, _ = client.chat_json([{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
                               DIGEST_SCHEMA, think=False)
    return {**out, "passthrough": False, "result": data}
