"""local_read: read files/directories locally and answer one question (map-reduce when large)."""
from __future__ import annotations

from pathlib import Path

from ..config import Config
from ..llm import estimate_tokens
from ..memory import CANDIDATES_FIELD
from ..safety import PathError, is_denied, resolve_in_root

PRUNE_DIRS = {".git", ".local-coder", "node_modules", ".venv", "venv", "__pycache__", ".superpowers", ".pytest_cache"}
MAX_FILE_BYTES = 2 * 1024 * 1024

ANSWER_SCHEMA = {
    "type": "object",
    "properties": {"answer": {"type": "string"}, "sources": {"type": "array", "items": {"type": "string"}},
                   **CANDIDATES_FIELD},
    "required": ["answer", "sources"],
}
POINTS_SCHEMA = {
    "type": "object",
    "properties": {"points": {"type": "array", "items": {
        "type": "object", "properties": {"text": {"type": "string"}, "source": {"type": "string"}},
        "required": ["text", "source"]}}},
    "required": ["points"],
}

SYSTEM = ("You read source files for a busy engineer and answer one question precisely. "
          "Cite sources as path:line. Do not speculate beyond the files. Reply in JSON.")


def _collect(root: Path, paths: list[str], deny: list[str]) -> tuple[list[tuple[str, str]], list[dict]]:
    root_r = Path(root).resolve()
    files: list[tuple[str, str]] = []
    skipped: list[dict] = []
    seen: set[Path] = set()

    def add_file(p: Path):
        rel = p.relative_to(root_r).as_posix()
        if p in seen:
            return
        seen.add(p)
        if is_denied(Path(rel), deny):
            skipped.append({"path": rel, "reason": "deny list"})
            return
        size = p.stat().st_size
        if size > MAX_FILE_BYTES:
            skipped.append({"path": rel, "reason": f"too large ({size // 1024} KB)"})
            return
        data = p.read_bytes()
        if b"\0" in data[:8192]:
            skipped.append({"path": rel, "reason": "binary"})
            return
        files.append((rel, data.decode("utf-8", errors="replace").replace("\r\n", "\n")))

    for raw in paths:
        try:
            target = root_r if raw in (".", "") else resolve_in_root(root_r, raw, [])
        except PathError as e:
            skipped.append({"path": raw, "reason": str(e)})
            continue
        if not target.exists():
            skipped.append({"path": raw, "reason": "does not exist"})
        elif target.is_file():
            add_file(target)
        else:
            for p in sorted(target.rglob("*")):
                if p.is_file() and not (set(p.relative_to(root_r).parts[:-1]) & PRUNE_DIRS):
                    add_file(p)
    return files, skipped


def _numbered(rel: str, text: str, start: int = 1) -> str:
    lines = text.splitlines()
    return f"=== {rel} ===\n" + "\n".join(f"{start + i}| {ln}" for i, ln in enumerate(lines)) + "\n"


def _chunks(files: list[tuple[str, str]], budget: int) -> list[str]:
    """Pack numbered file blocks into chunks of at most `budget` tokens; split big files by lines."""
    blocks: list[str] = []
    for rel, text in files:
        whole = _numbered(rel, text)
        if estimate_tokens(whole) <= budget:
            blocks.append(whole)
            continue
        lines = text.splitlines()
        per = max(20, (budget * 3) // max(1, max(len(x) + 8 for x in lines) if lines else 1))
        for i in range(0, len(lines), per):
            blocks.append(_numbered(f"{rel} (lines {i + 1}-{min(len(lines), i + per)})", "\n".join(lines[i:i + per]), i + 1))
    chunks, cur = [], ""
    for b in blocks:
        if cur and estimate_tokens(cur + b) > budget:
            chunks.append(cur)
            cur = ""
        cur += b
    if cur:
        chunks.append(cur)
    return chunks


def read(client, cfg: Config, root: Path, paths: list[str], question: str, max_answer_words: int = 300,
         extra_context: str = "", memory=None, remember: str | None = None) -> dict:
    files, skipped = _collect(Path(root), paths, cfg.deny_patterns)
    if not files:
        return {"answer": "", "sources": [], "skipped": skipped, "chunks": 0, "memory_candidates": [],
                "error": "no readable files"}
    if memory is not None:
        extra_context = "\n\n".join(x for x in (extra_context, memory.context_for([r for r, _ in files])) if x)
    result = _answer(client, cfg, files, skipped, question, max_answer_words, extra_context)
    if remember and memory is not None and result["answer"]:
        try:
            memory.save(remember, result["answer"], question[:120], [r for r, _ in files])
            result["remembered"] = remember
        except ValueError as e:
            result["memory_error"] = str(e)
    return result


def _answer(client, cfg, files, skipped, question, max_answer_words, extra_context) -> dict:
    budget = max(200, cfg.input_budget_tokens - estimate_tokens(question + extra_context) - 600)
    chunks = _chunks(files, budget)
    sys_msg = {"role": "system", "content": SYSTEM + (f"\n\n{extra_context}" if extra_context else "")}
    if len(chunks) == 1:
        user = f"Question: {question}\nAnswer in at most {max_answer_words} words.\n\n{chunks[0]}"
        data, _ = client.chat_json([sys_msg, {"role": "user", "content": user}], ANSWER_SCHEMA, think=False)
        return {"answer": data.get("answer", ""), "sources": data.get("sources", []), "skipped": skipped,
                "chunks": 1, "memory_candidates": data.get("memory_candidates", [])}
    notes: list[str] = []
    for i, ch in enumerate(chunks, 1):
        user = (f"Question: {question}\nThis is part {i} of {len(chunks)}. Extract only facts relevant to the "
                f"question, each with its source path:line.\n\n{ch}")
        data, _ = client.chat_json([sys_msg, {"role": "user", "content": user}], POINTS_SCHEMA, think=False)
        notes.extend(f"- {p.get('text', '')} ({p.get('source', '')})" for p in data.get("points", []))
    joined = "\n".join(notes)[: budget * 3]
    user = (f"Question: {question}\nAnswer in at most {max_answer_words} words using only these "
            f"Notes from parts of the files:\n{joined}")
    data, _ = client.chat_json([sys_msg, {"role": "user", "content": user}], ANSWER_SCHEMA, think=False)
    return {"answer": data.get("answer", ""), "sources": data.get("sources", []), "skipped": skipped,
            "chunks": len(chunks), "memory_candidates": data.get("memory_candidates", [])}
