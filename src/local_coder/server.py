"""MCP server (stdio) exposing the local model to Claude Code / other MCP clients."""
from __future__ import annotations

import contextlib
import os
import subprocess
from pathlib import Path
from typing import Literal

import anyio
from mcp.server.mcpserver import MCPServer

from . import server_mgr
from .config import load_config
from .jobs import Job
from .llm import LlamaClient, LLMError
from .memory import MemoryStore
from .safety import PathError, check_root
from .server_mgr import ServerError
from .state import Busy
from .stats import log_job, summary
from .tools.digest import digest
from .tools.implement import implement
from .tools.read import read

INSTRUCTIONS = """Local Qwen3.6-35B-A3B model on this machine. Use it to save cloud tokens.
Most cloud cost comes from content sitting in your context and being re-read every turn, so READING is what to
offload first: do not Read files over ~200 lines, whole directories, bundles, logs, long diffs or test output
yourself; ask the local model and keep only its answer. Tell your subagents to do the same.
- local_read: answer a question about large files/directories without reading them yourself.
- local_digest: run a command (tests/build) and get only the failures.
- local_implement: hand a precise spec + test command to the local model; it edits only the listed files,
  runs the tests itself (up to 3 rounds) and returns a diff. ALWAYS review the diff and test result before
  accepting; call local_revert(job_id) to undo. Delegate when the spec is much shorter than the code
  (boilerplate, data, CSS/HTML, test scaffolding, pure functions); write tiny edits yourself.
- local_memory: long-term project memory that YOU curate (save what is durable and useful; the local model only
  suggests memory_candidates).
Design, cross-module decisions, security-sensitive code and final acceptance stay with you.
Pass `root` as the absolute project path."""

app = MCPServer("local-coder", instructions=INSTRUCTIONS)
EXPECTED_ERRORS = (ServerError, LLMError, PathError, Busy, ValueError, FileNotFoundError)


def _root(root: str | None) -> Path:
    return check_root(Path(root) if root else Path(os.getcwd()))


async def _run(fn):
    try:
        return await anyio.to_thread.run_sync(fn)
    except EXPECTED_ERRORS as e:
        return {"status": "error", "error": str(e)}


@contextlib.contextmanager
def _usage_logged(root: Path, tool: str, client: LlamaClient):
    """Log local token usage for a read/digest call whether it succeeds or raises (if the model was called)."""
    status, error = "ok", None
    try:
        yield
    except Exception as e:
        status, error = "error", str(e)[:300]
        raise
    finally:
        if client.totals["calls"]:
            rec = {"tool": tool, "status": status, "profile": client.last_profile,
                   "local_tokens": {"prompt": client.totals["prompt"], "gen": client.totals["gen"]}}
            if error:
                rec["error"] = error
            log_job(root, rec)


def _strip(d: dict) -> dict:
    return {k: v for k, v in d.items() if not k.startswith("_")}


@app.tool()
async def local_implement(spec: str, files: list[str], test_cmd: str, context_files: list[str] | None = None,
                          max_attempts: int = 3, root: str | None = None, profile: str | None = None) -> dict:
    """Have the LOCAL model implement a precise spec, self-testing with `test_cmd` (run in the project root).
    `files`: the only files it may change/create (relative paths). `context_files`: read-only references.
    Returns status (passed/failed/error/busy), unified diff, test summary, attempts, job_id, memory_candidates.
    Changes stay on disk even on failure: review the diff, then accept or call local_revert(job_id).
    Write specs with exact names, inputs/outputs and edge cases; the local model misses unstated details."""
    def work():
        cfg = load_config()
        r = _root(root)
        return _strip(implement(LlamaClient(cfg, profile=profile), cfg, r, spec, files, test_cmd,
                                context_files or [], max_attempts, memory=MemoryStore(r, cfg.deny_patterns)))
    return await _run(work)


@app.tool()
async def local_read(paths: list[str], question: str, max_answer_words: int = 300, root: str | None = None,
                     remember: str | None = None, profile: str | None = None) -> dict:
    """Have the LOCAL model read files or directories (relative paths; '.' = whole project) and answer one
    question with path:line sources. Large inputs are processed in chunks. Skipped files are listed.
    Set `remember` to a memory name (a-z, 0-9, '-') to store the answer in long-term memory.
    Returns answer, sources, skipped, chunks, memory_candidates. Use instead of reading big files yourself."""
    def work():
        cfg = load_config()
        r = _root(root)
        client = LlamaClient(cfg, profile=profile)
        with _usage_logged(r, "read", client):
            out = read(client, cfg, r, paths, question, max_answer_words, memory=MemoryStore(r, cfg.deny_patterns),
                       remember=remember)
        tok = {"prompt": client.totals["prompt"], "gen": client.totals["gen"]}
        return {"status": "error" if out.get("error") else "ok", **_strip(out), "profile": client.last_profile,
                "local_tokens": tok}
    return await _run(work)


@app.tool()
async def local_digest(cmd: str | None = None, text: str | None = None, focus: str | None = None,
                       root: str | None = None, profile: str | None = None) -> dict:
    """Run `cmd` in the project root (or take `text`) and have the LOCAL model condense the output into
    {ok, failures[{id, reason, location}], summary}. Short output is returned verbatim without the model.
    Use for test/build/lint runs where you only need what failed."""
    def work():
        cfg = load_config()
        r = _root(root)
        client = LlamaClient(cfg, profile=profile)
        with _usage_logged(r, "digest", client):
            out = digest(client, cfg, r, cmd, text, focus)
        tok = {"prompt": client.totals["prompt"], "gen": client.totals["gen"]}
        return {"status": "error" if out.get("error") else "ok", **out, "profile": client.last_profile,
                "local_tokens": tok}
    return await _run(work)


@app.tool()
async def local_revert(job_id: str, root: str | None = None) -> dict:
    """Undo a local_implement job: restore every file it was allowed to change and delete files it created."""
    def work():
        cfg = load_config()
        Job.load(_root(root), job_id, cfg.deny_patterns).revert()
        return {"status": "ok", "reverted": job_id}
    return await _run(work)


@app.tool()
async def local_memory(action: Literal["list", "get", "save", "delete"], name: str | None = None,
                       content: str | None = None, description: str | None = None,
                       sources: list[str] | None = None, root: str | None = None) -> dict:
    """Long-term project memory that YOU (Claude) curate, stored in <root>/.local-coder/memory/.
    save: name (a-z0-9-), content, one-line description, optional source files (memory goes stale when they change).
    list: index with stale flags. get/delete: by name. The local model sees the index and relevant entries
    automatically. Save only durable, reusable facts (architecture, conventions, how to run things); never secrets."""
    def work():
        cfg = load_config()
        m = MemoryStore(_root(root), cfg.deny_patterns)
        if action == "list":
            return {"status": "ok", "items": m.list()}
        if not name:
            raise ValueError("name is required")
        if action == "get":
            return {"status": "ok", "name": name, "content": m.get(name)}
        if action == "delete":
            m.delete(name)
            return {"status": "ok", "deleted": name}
        if not content or not description:
            raise ValueError("save needs content and description")
        m.save(name, content, description, sources or [])
        return {"status": "ok", "saved": name}
    return await _run(work)


def _gpu() -> str:
    try:
        return subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader"],
                              capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


@app.tool()
async def local_status(root: str | None = None) -> dict:
    """Show whether the local llama-server is running, which profile (quality/compact), free memory, GPU memory,
    and how many tokens the local model has processed for this project."""
    def work():
        cfg = load_config()
        sj = server_mgr._read_server_json(cfg) or {}
        r = _root(root)
        return {"status": "ok", "server_online": server_mgr._health(cfg), "profile": sj.get("profile"),
                "default_profile": cfg.default_profile, "available_memory_gb": round(server_mgr._available_gb(), 1),
                "gpu_memory": _gpu(), "usage": summary(r), "memories": len(MemoryStore(r, cfg.deny_patterns).list())}
    return await _run(work)


def main() -> None:
    # Any running local-coder process cleans up an idle llama-server, even one started by a closed session.
    server_mgr._start_watchdog(load_config())
    app.run("stdio")


if __name__ == "__main__":
    main()
