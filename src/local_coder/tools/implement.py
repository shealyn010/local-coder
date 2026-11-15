"""local_implement: local model writes code against a spec, runs the tests itself, retries with feedback."""
from __future__ import annotations

import json
from pathlib import Path

from ..config import Config
from ..jobs import Edit, Job, NewFile
from ..llm import estimate_tokens
from ..memory import CANDIDATES_FIELD
from ..proc import run_cmd
from ..safety import PathError, resolve_in_root
from ..state import Busy, job_lock
from ..stats import log_job
from .digest import digest

EDIT_SCHEMA = {
    "type": "object",
    "properties": {
        "edits": {"type": "array", "items": {
            "type": "object",
            "properties": {"path": {"type": "string"}, "search": {"type": "string"}, "replace": {"type": "string"}},
            "required": ["path", "search", "replace"]}},
        "new_files": {"type": "array", "items": {
            "type": "object",
            "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
            "required": ["path", "content"]}},
        "notes": {"type": "string"},
        **CANDIDATES_FIELD,
    },
    "required": ["edits", "new_files", "notes"],
}

SYSTEM = """You are a careful programmer working inside an existing project.
Implement exactly the specification. Follow every detail of it; re-read it before answering.
You may only change or create the files listed under "Files you may change".
Express changes as search/replace edits: `search` must be copied exactly from the current file and must occur
exactly once (include enough surrounding lines to make it unique); `replace` is the new text.
Create new files with `new_files`. Keep changes minimal; do not reformat unrelated code.
Put a short explanation in `notes`. Reply in JSON."""


def _file_block(root: Path, rel: str, deny: list[str]) -> str:
    p = resolve_in_root(root, rel, deny)
    if not p.is_file():
        return f"=== {rel} === (does not exist yet; create it with new_files)\n"
    return f"=== {rel} ===\n" + p.read_bytes().decode("utf-8", errors="replace").replace("\r\n", "\n") + "\n"


def _build_prompt(root: Path, cfg: Config, spec: str, files: list[str], context_files: list[str],
                  test_cmd: str, feedback: str, notes: list[str]) -> str:
    parts = [f"## Specification\n{spec}\n", f"## Acceptance command\n`{test_cmd}`\n",
             "## Files you may change\n" + "".join(_file_block(root, f, cfg.deny_patterns) for f in files)]
    used = estimate_tokens("".join(parts) + feedback)
    if context_files:
        ctx = "## Reference files (read-only)\n"
        for rel in context_files:
            try:
                block = _file_block(root, rel, cfg.deny_patterns)
            except PathError as e:
                notes.append(f"reference skipped: {e}")
                continue
            if used + estimate_tokens(ctx + block) > cfg.input_budget_tokens:
                notes.append(f"reference {rel} truncated/skipped to fit the local context budget")
                room = max(0, (cfg.input_budget_tokens - used - estimate_tokens(ctx)) * 3)
                if room > 200:
                    ctx += block[:room] + "\n...[truncated]\n"
                break
            ctx += block
        parts.append(ctx)
    if feedback:
        parts.append(f"## Feedback from your previous attempt\n{feedback}\n")
    return "\n".join(parts)


def implement(client, cfg: Config, root: Path, spec: str, files: list[str], test_cmd: str,
              context_files: list[str] | None = None, max_attempts: int | None = None,
              extra_context: str = "", memory=None) -> dict:
    root = Path(root)
    context_files = context_files or []
    max_attempts = max_attempts or cfg.max_attempts
    if memory is not None:
        extra_context = "\n\n".join(x for x in (extra_context, memory.context_for(list(files) + context_files)) if x)
    base = {"memory_candidates": [], "job_id": None, "attempts": 0, "diff": "", "tests": {}, "notes": "", "profile": None,
            "local_tokens": {"prompt": 0, "gen": 0}}
    try:
        lock = job_lock(cfg.state_dir)
        lock.__enter__()
    except Busy as e:
        return {**base, "status": "busy", "error": str(e)}
    try:
        try:
            job = Job.create(root, files, cfg.deny_patterns)
        except PathError as e:
            return {**base, "status": "error", "error": str(e)}
        p0, g0 = client.totals["prompt"], client.totals["gen"]
        notes: list[str] = []
        feedback, status, tests, attempts, model_notes = "", "failed", {}, 0, ""
        files_tokens = estimate_tokens("".join(_file_block(root, f, cfg.deny_patterns) for f in files))
        if files_tokens > cfg.input_budget_tokens:
            return {**base, "job_id": job.job_id, "status": "error",
                    "error": f"files to change are too large for the local context (~{files_tokens} tokens)"}
        sys_msg = {"role": "system", "content": SYSTEM + (f"\n\n{extra_context}" if extra_context else "")}
        for attempts in range(1, max_attempts + 1):
            user = _build_prompt(root, cfg, spec, files, context_files, test_cmd, feedback, notes)
            data, res = client.chat_json([sys_msg, {"role": "user", "content": user}], EDIT_SCHEMA, think=True)
            if res.finish == "length":
                feedback = "Your reasoning was too long and got cut off. Think less and output the edits directly."
                continue
            model_notes = data.get("notes", "")
            errs = job.apply(
                [Edit(e["path"], e["search"], e["replace"]) for e in data.get("edits", [])],
                [NewFile(n["path"], n["content"]) for n in data.get("new_files", [])],
            )
            if errs:
                feedback = "Your edits could not be applied (nothing was written):\n" + "\n".join(f"- {e}" for e in errs)
                continue
            r = run_cmd(test_cmd, root, cfg.cmd_timeout_s)
            if r.exit_code == 0 and not r.timed_out:
                status = "passed"
                tests = {"exit_code": 0, "timed_out": False, "summary": "\n".join(r.output.strip().splitlines()[-5:])}
                break
            dg = digest(client, cfg, root, text=r.output, focus="test failures")
            tests = {"exit_code": r.exit_code, "timed_out": r.timed_out, "summary": dg["result"]}
            summary = dg["result"] if isinstance(dg["result"], str) else json.dumps(dg["result"], ensure_ascii=False)
            feedback = f"Tests failed (exit code {r.exit_code}):\n{summary}\n\nCurrent diff vs. original:\n{job.diff()}"
        out = {
            **base, "status": status, "job_id": job.job_id, "attempts": attempts, "diff": job.diff(),
            "tests": tests, "notes": "\n".join([model_notes, *notes]).strip(), "profile": client.last_profile,
            "local_tokens": {"prompt": client.totals["prompt"] - p0, "gen": client.totals["gen"] - g0},
            "memory_candidates": data.get("memory_candidates", []) if attempts else [],
        }
        log_job(root, {"tool": "implement", "job_id": job.job_id, "status": status, "attempts": attempts,
                       "profile": client.last_profile, "local_tokens": out["local_tokens"]})
        return out
    finally:
        lock.__exit__(None, None, None)
