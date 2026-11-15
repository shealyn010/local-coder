"""Run shell commands with a hard timeout that kills the whole process tree."""
from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

import psutil


@dataclass(frozen=True)
class CmdResult:
    exit_code: int | None
    output: str
    timed_out: bool
    seconds: float


def decode_output(data: bytes) -> str:
    for enc in ("utf-8", "gbk"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _kill_tree(pid: int) -> None:
    try:
        parent = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return
    procs = parent.children(recursive=True) + [parent]
    for p in procs:
        try:
            p.kill()
        except psutil.NoSuchProcess:
            pass
    psutil.wait_procs(procs, timeout=5)


def run_cmd(cmd: str, cwd: Path, timeout_s: int) -> CmdResult:
    t0 = time.time()
    proc = subprocess.Popen(cmd, shell=True, cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL)
    try:
        out, _ = proc.communicate(timeout=timeout_s)
        return CmdResult(proc.returncode, decode_output(out or b""), False, round(time.time() - t0, 2))
    except subprocess.TimeoutExpired:
        _kill_tree(proc.pid)
        try:
            out, _ = proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            out = b""
        text = decode_output(out or b"") + f"\n[local-coder] command timed out after {timeout_s}s and was killed"
        return CmdResult(None, text, True, round(time.time() - t0, 2))
