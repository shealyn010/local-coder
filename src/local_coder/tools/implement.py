"""local_implement: local model writes code against a spec, runs the tests itself, retries with feedback."""
from __future__ import annotations

import json
import re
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

FAILURE_MARKERS = ("= FAILURES =", "= ERRORS =", "Traceback (most recent call last)")
_TB_FILE = re.compile(r'File "([^"]+)", line (\d+)')
_PYTEST_LOC = re.compile(r"^([\w./\\:-]+\.py):(\d+):", re.MULTILINE)


def failure_excerpt(output: str, max_chars: int = 3000) -> str:
    """The part of a test run that explains the failure, capped (keeps the head and the tail)."""
    starts = [i for i in (output.find(m) for m in FAILURE_MARKERS) if i >= 0]
    text = (output[min(starts):] if starts else output).strip()
    if len(text) <= max_chars:
        return text
    head = max_chars // 3
    return text[:head] + "\n...[truncated]...\n" + text[-(max_chars - head):]


def relevant_lines(root: Path, output: str, files: list[str], context: int = 3, max_snippets: int = 5) -> str:
    """Numbered source lines around every location in `output` that points into one of `files`."""
    root_r = Path(root).resolve()
    allowed = {f.replace("\\", "/").removeprefix("./") for f in files}
    hits: list[tuple[str, int]] = []
    for m in [*_TB_FILE.finditer(output), *_PYTEST_LOC.finditer(output)]:
        raw, line = m.group(1), int(m.group(2))
        p = Path(raw)
        try:
            rel = p.resolve().relative_to(root_r).as_posix() if p.is_absolute() else raw.replace("\\", "/")
        except ValueError:
            continue
        if rel in allowed and (rel, line) not in hits:
            hits.append((rel, line))
    blocks = []
    for rel, line in hits[:max_snippets]:
        try:
            src = (root_r / rel).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        lo, hi = max(1, line - context), min(len(src), line + context)
        body = "\n".join(f"{n}| {src[n - 1]}" for n in range(lo, hi + 1))
        blocks.append(f"=== {rel} (around line {line}) ===\n{body}")
    return "\n".join(blocks)


def _changes_summary(job: Job) -> str:
    created = [r for r in job.allowed if not job.existed.get(r) and (job.root / r).is_file()]
    modified = [r for r in job.allowed if job.existed.get(r)]
    parts = [f"created: {r} (current content is shown above)" for r in created]
    d = job.diff(only=modified) if modified else ""
    if d:
        parts.append("diff of modified files vs. original:\n" + d)
    return "\n".join(parts) or "(no changes on disk)"


def _archive(job: Job, attempt: int, record: dict) -> None:
    (job.dir / f"attempt_{attempt}.json").write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")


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


def _failure_feedback(job: Job, root: Path, files: list[str], output: str, exit_code, timed_out: bool) -> str:
    snippets = relevant_lines(root, output, files) or "(no locations in the files you may change)"
    return (
        f"Tests failed (exit code {exit_code}{', timed out' if timed_out else ''}). Failure output:\n"
        f"```\n{failure_excerpt(output)}\n```\n\n"
        f"Relevant lines (current files):\n{snippets}\n\n"
        f"Changes so far:\n{_changes_summary(job)}\n\n"
        "Find the root cause of the first error above and fix it with minimal edits. Base `search` strings on the "
        'current file contents shown under "Files you may change"; do not rewrite files that already work.'
    )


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
    job = None
    p0, g0 = client.totals["prompt"], client.totals["gen"]
    try:
        try:
            job = Job.create(root, files, cfg.deny_patterns)
        except PathError as e:
            return {**base, "status": "error", "error": str(e)}
        notes: list[str] = []
        feedback, status, tests, attempts, model_notes, data = "", "failed", {}, 0, "", {}
        files_tokens = estimate_tokens("".join(_file_block(root, f, cfg.deny_patterns) for f in files))
        if files_tokens > cfg.input_budget_tokens:
            return {**base, "job_id": job.job_id, "status": "error",
                    "error": f"files to change are too large for the local context (~{files_tokens} tokens)"}
        sys_msg = {"role": "system", "content": SYSTEM + (f"\n\n{extra_context}" if extra_context else "")}
        last_output = ""
        for attempts in range(1, max_attempts + 1):
            user = _build_prompt(root, cfg, spec, files, context_files, test_cmd, feedback, notes)
            data, res = client.chat_json([sys_msg, {"role": "user", "content": user}], EDIT_SCHEMA, think=True)
            record = {"prompt": user, "response": data, "finish": res.finish}
            if res.finish == "length":
                feedback = "Your reasoning was too long and got cut off. Think less and output the edits directly."
                _archive(job, attempts, record)
                continue
            model_notes = data.get("notes", "")
            errs = job.apply(
                [Edit(e["path"], e["search"], e["replace"]) for e in data.get("edits", [])],
                [NewFile(n["path"], n["content"]) for n in data.get("new_files", [])],
            )
            record["apply_errors"] = errs
            if errs:
                feedback = "Your edits could not be applied (nothing was written):\n" + "\n".join(f"- {e}" for e in errs)
                _archive(job, attempts, record)
                continue
            r = run_cmd(test_cmd, root, cfg.cmd_timeout_s)
            last_output = r.output
            record.update(test_exit_code=r.exit_code, test_timed_out=r.timed_out, test_output=r.output[-20000:])
            _archive(job, attempts, record)
            if r.exit_code == 0 and not r.timed_out:
                status = "passed"
                tests = {"exit_code": 0, "timed_out": False, "summary": "\n".join(r.output.strip().splitlines()[-5:])}
                break
            tests = {"exit_code": r.exit_code, "timed_out": r.timed_out, "summary": failure_excerpt(r.output)}
            feedback = _failure_feedback(job, root, files, r.output, r.exit_code, r.timed_out)
        if status != "passed" and last_output:
            tests["summary"] = digest(client, cfg, root, text=last_output, focus="test failures")["result"]
        out = {
            **base, "status": status, "job_id": job.job_id, "attempts": attempts, "diff": job.diff(),
            "tests": tests, "notes": "\n".join([model_notes, *notes]).strip(), "profile": client.last_profile,
            "local_tokens": {"prompt": client.totals["prompt"] - p0, "gen": client.totals["gen"] - g0},
            "memory_candidates": data.get("memory_candidates", []) if attempts else [],
        }
        log_job(root, {"tool": "implement", "job_id": job.job_id, "status": status, "attempts": attempts,
                       "profile": client.last_profile, "local_tokens": out["local_tokens"]})
        return out
    except Exception as e:
        # Jobs that end in an exception (bad JSON after retries, server failure...) still cost local tokens:
        # record them so usage statistics stay complete.
        log_job(root, {"tool": "implement", "job_id": job.job_id if job else None, "status": "error",
                       "error": str(e)[:300], "profile": client.last_profile,
                       "local_tokens": {"prompt": client.totals["prompt"] - p0, "gen": client.totals["gen"] - g0}})
        raise
    finally:
        lock.__exit__(None, None, None)
