"""Path confinement and deny-list checks."""
from __future__ import annotations

import fnmatch
from pathlib import Path, PurePosixPath, PureWindowsPath


class PathError(ValueError):
    pass


def is_denied(path: Path, patterns: list[str]) -> bool:
    parts = [p for p in Path(path).parts if p not in ("/", "\\")]
    return any(fnmatch.fnmatch(part.lower(), pat.lower()) for part in parts for pat in patterns)


def resolve_in_root(root: Path, rel: str, deny_patterns: list[str]) -> Path:
    """Resolve `rel` under `root`; reject absolute paths, escapes and denied paths."""
    if not rel or PureWindowsPath(rel).is_absolute() or PureWindowsPath(rel).drive or PurePosixPath(rel).is_absolute():
        raise PathError(f"path must be relative to the project root: {rel!r}")
    root_r = Path(root).resolve()
    target = (root_r / rel).resolve()
    if target != root_r and root_r not in target.parents:
        raise PathError(f"path escapes the project root: {rel!r}")
    if is_denied(target.relative_to(root_r), deny_patterns):
        raise PathError(f"path is on the deny list: {rel!r}")
    return target


def check_root(root: Path) -> Path:
    """Validate a project root passed in by an MCP client and return it resolved."""
    path_str = str(root).lower().replace("\\", "/")
    if "/packages/openai.codex" in path_str and "/#!sandbox" in path_str:
        raise PathError(f"root is inside the Codex sandbox ({root}); local-coder runs outside the sandbox and cannot see files there. Copy the project into your workspace instead.")
    if not root.exists() or not root.is_dir():
        raise PathError(f"path does not exist: {root}")
    return Path(root).resolve()
