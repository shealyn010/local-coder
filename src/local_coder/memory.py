"""Claude-led long-term project memory under <root>/.local-coder/memory/."""
from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path

from .jobs import ensure_workdir
from .llm import estimate_tokens
from .safety import PathError, is_denied, resolve_in_root

NAME_RE = re.compile(r"^[a-z0-9-]{1,60}$")
SECRET_MARKERS = ("sk-", "-----BEGIN")
CANDIDATES_FIELD = {"memory_candidates": {"type": "array", "items": {"type": "string"}, "maxItems": 3}}


def _sha(p: Path) -> str | None:
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None


class MemoryStore:
    def __init__(self, root: Path, deny: list[str]):
        self.root = Path(root)
        self.deny = deny
        self.dir = self.root / ".local-coder" / "memory"

    # ---- storage ----------------------------------------------------
    def _path(self, name: str) -> Path:
        if not NAME_RE.match(name or ""):
            raise ValueError(f"memory name must match [a-z0-9-]{{1,60}}: {name!r}")
        return self.dir / f"{name}.md"

    def _read(self, p: Path) -> tuple[dict, str]:
        text = p.read_text(encoding="utf-8")
        _, head, body = text.split("---\n", 2)
        meta = json.loads(head)
        return meta, body.lstrip("\n")

    def _write_index(self) -> None:
        lines = [f"- [{m['name']}]({m['name']}.md) — {m['description']}" for m in self.list()]
        (self.dir / "MEMORY.md").write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")

    def save(self, name: str, content: str, description: str, sources: list[str] | None = None) -> None:
        p = self._path(name)
        if any(m in content for m in SECRET_MARKERS):
            raise ValueError("refusing to store something that looks like a secret")
        hashes: dict[str, str | None] = {}
        for rel in sources or []:
            if is_denied(Path(rel), self.deny):
                raise ValueError(f"source is on the deny list: {rel}")
            try:
                hashes[rel.replace("\\", "/")] = _sha(resolve_in_root(self.root, rel, self.deny))
            except PathError as e:
                raise ValueError(str(e)) from e
        ensure_workdir(self.root)
        self.dir.mkdir(parents=True, exist_ok=True)
        now = time.time()
        created = self._read(p)[0].get("created", now) if p.is_file() else now
        meta = {"name": name, "description": description.strip().replace("\n", " "), "sources": hashes,
                "created": created, "updated": now}
        p.write_text("---\n" + json.dumps(meta, ensure_ascii=False) + "\n---\n" + content.strip() + "\n", encoding="utf-8")
        self._write_index()

    def get(self, name: str) -> str:
        p = self._path(name)
        if not p.is_file():
            raise FileNotFoundError(f"no memory named {name!r}")
        return self._read(p)[1]

    def delete(self, name: str) -> None:
        p = self._path(name)
        if not p.is_file():
            raise FileNotFoundError(f"no memory named {name!r}")
        p.unlink()
        self._write_index()

    def _stale(self, meta: dict) -> bool:
        for rel, h in meta.get("sources", {}).items():
            try:
                if _sha(resolve_in_root(self.root, rel, self.deny)) != h:
                    return True
            except PathError:
                return True
        return False

    def _entries(self) -> list[tuple[dict, str]]:
        if not self.dir.is_dir():
            return []
        out = []
        for p in self.dir.glob("*.md"):
            if p.name == "MEMORY.md":
                continue
            try:
                out.append(self._read(p))
            except (ValueError, OSError):
                continue
        return sorted(out, key=lambda e: e[0]["updated"], reverse=True)

    def list(self) -> list[dict]:
        return [{"name": m["name"], "description": m["description"], "stale": self._stale(m),
                 "updated": time.strftime("%Y-%m-%d %H:%M", time.localtime(m["updated"]))}
                for m, _ in self._entries()]

    # ---- prompt context -------------------------------------------------
    def context_for(self, files: list[str], budget_tokens: int = 3000) -> str:
        entries = self._entries()
        if not entries:
            return ""
        wanted = {f.replace("\\", "/") for f in files}
        index = "\n".join(f"- {m['name']}: {m['description']}" for m, _ in entries)
        out = "## Project memory (index)\n" + index + "\n"
        used = estimate_tokens(out)
        for meta, body in entries:
            if not (set(meta.get("sources", {})) & wanted) or self._stale(meta):
                continue
            block = f"\n## Memory: {meta['name']}\n{body}"
            if used + estimate_tokens(block) > budget_tokens:
                continue
            out += block
            used += estimate_tokens(block)
        return out
