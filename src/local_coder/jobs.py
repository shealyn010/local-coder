"""Job workspace: backups, atomic search/replace edits, diff and revert."""
from __future__ import annotations

import difflib
import json
import secrets
import time
from dataclasses import dataclass
from pathlib import Path

from .safety import PathError, resolve_in_root

JOBS_DIR = ".local-coder"


@dataclass(frozen=True)
class Edit:
    path: str
    search: str
    replace: str


@dataclass(frozen=True)
class NewFile:
    path: str
    content: str


def _norm(rel: str) -> str:
    rel = rel.replace("\\", "/")
    while rel.startswith("./"):
        rel = rel[2:]
    return rel


def ensure_workdir(root: Path) -> Path:
    d = Path(root) / JOBS_DIR
    d.mkdir(parents=True, exist_ok=True)
    gi = d / ".gitignore"
    if not gi.exists():
        gi.write_text("*\n", encoding="utf-8")
    return d


def _decode(data: bytes) -> tuple[str, bool]:
    text = data.decode("utf-8")
    crlf = b"\r\n" in data
    return text.replace("\r\n", "\n"), crlf


def _encode(text: str, crlf: bool) -> bytes:
    if crlf:
        text = text.replace("\r\n", "\n").replace("\n", "\r\n")
    return text.encode("utf-8")


class Job:
    def __init__(self, root: Path, job_id: str, allowed: list[str], existed: dict[str, bool], deny: list[str]):
        self.root = Path(root)
        self.job_id = job_id
        self.allowed = allowed
        self.existed = existed
        self.deny = deny
        self.dir = self.root / JOBS_DIR / "jobs" / job_id

    # ---- lifecycle -------------------------------------------------
    @classmethod
    def create(cls, root: Path, allowed: list[str], deny: list[str]) -> "Job":
        root = Path(root)
        ensure_workdir(root)
        job_id = time.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(2)
        allowed = [_norm(a) for a in allowed]
        for rel in allowed:
            if resolve_in_root(root, rel, deny).is_dir():
                raise PathError(f"{rel!r} is a directory; list individual files to change")
        job = cls(root, job_id, allowed, {}, deny)
        before = job.dir / "before"
        before.mkdir(parents=True)
        for rel in allowed:
            target = resolve_in_root(root, rel, deny)
            job.existed[rel] = target.is_file()
            if target.is_file():
                dst = before / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(target.read_bytes())
        (job.dir / "meta.json").write_text(
            json.dumps({"allowed": allowed, "existed": job.existed}, ensure_ascii=False), encoding="utf-8"
        )
        return job

    @classmethod
    def load(cls, root: Path, job_id: str, deny: list[str]) -> "Job":
        d = Path(root) / JOBS_DIR / "jobs" / job_id
        if not job_id or "/" in job_id or "\\" in job_id or not (d / "meta.json").is_file():
            raise FileNotFoundError(f"unknown job_id: {job_id!r}")
        meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        return cls(Path(root), job_id, meta["allowed"], meta["existed"], deny)

    # ---- edits -----------------------------------------------------
    def apply(self, edits: list[Edit], new_files: list[NewFile]) -> list[str]:
        """Validate everything first; write only if there are no errors."""
        errors: list[str] = []
        pending: dict[str, tuple[Path, str, bool]] = {}  # rel -> (path, text, crlf)

        def target_for(rel: str) -> Path | None:
            rel_n = _norm(rel)
            if rel_n not in self.allowed:
                errors.append(f"{rel}: not allowed (allowed files: {', '.join(self.allowed)})")
                return None
            try:
                return resolve_in_root(self.root, rel_n, self.deny)
            except PathError as e:
                errors.append(str(e))
                return None

        for nf in new_files:
            p = target_for(nf.path)
            if p is not None:
                pending[_norm(nf.path)] = (p, nf.content.replace("\r\n", "\n"), False)

        for i, ed in enumerate(edits):
            p = target_for(ed.path)
            if p is None:
                continue
            rel = _norm(ed.path)
            if rel in pending:
                _, text, crlf = pending[rel]
            elif p.is_file():
                try:
                    text, crlf = _decode(p.read_bytes())
                except UnicodeDecodeError:
                    errors.append(f"{ed.path}: file is not UTF-8 text")
                    continue
            elif not ed.search:
                # Models sometimes "create" a file as an edit with an empty search; accept that as a new file.
                pending[rel] = (p, ed.replace.replace("\r\n", "\n"), False)
                continue
            else:
                errors.append(f"{ed.path}: edit #{i}: file does not exist (use new_files to create it)")
                continue
            search = ed.search.replace("\r\n", "\n")
            if not search:
                errors.append(f"{ed.path}: edit #{i}: search text is empty; copy the exact text to replace")
                continue
            n = text.count(search)
            if n == 0:
                errors.append(f"{ed.path}: edit #{i}: search text not found")
                continue
            if n > 1:
                errors.append(f"{ed.path}: edit #{i}: search text matches {n} times; make it unique")
                continue
            pending[rel] = (p, text.replace(search, ed.replace.replace("\r\n", "\n"), 1), crlf)

        if errors:
            return errors
        for p, text, crlf in pending.values():
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(_encode(text, crlf))
        return []

    # ---- inspection / undo ----------------------------------------
    def _before_text(self, rel: str) -> str | None:
        b = self.dir / "before" / rel
        return b.read_bytes().decode("utf-8", errors="replace").replace("\r\n", "\n") if b.is_file() else None

    def diff(self, only: list[str] | None = None) -> str:
        out: list[str] = []
        wanted = {_norm(r) for r in only} if only is not None else None
        for rel in self.allowed:
            if wanted is not None and rel not in wanted:
                continue
            before = self._before_text(rel)
            cur_p = self.root / rel
            after = cur_p.read_bytes().decode("utf-8", errors="replace").replace("\r\n", "\n") if cur_p.is_file() else None
            if before == after:
                continue
            out.extend(
                difflib.unified_diff(
                    (before or "").splitlines(keepends=True),
                    (after or "").splitlines(keepends=True),
                    fromfile=f"a/{rel}" if before is not None else "/dev/null",
                    tofile=f"b/{rel}" if after is not None else "/dev/null",
                )
            )
        return "".join(line if line.endswith("\n") else line + "\n" for line in out)

    def revert(self) -> None:
        for rel in self.allowed:
            target = resolve_in_root(self.root, rel, self.deny)
            if self.existed.get(rel):
                target.write_bytes((self.dir / "before" / rel).read_bytes())
            elif target.exists():
                target.unlink()
