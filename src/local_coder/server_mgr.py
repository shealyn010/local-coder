"""Start / reuse / fall back / idle-stop the local llama-server."""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import httpx
import psutil

from .config import Config, Profile
from .state import file_lock, read_last_used, touch_last_used


class ServerError(RuntimeError):
    pass


@dataclass(frozen=True)
class ServerInfo:
    profile: str
    base_url: str
    pid: int | None
    owned: bool
    note: str


# ---- small seams (monkeypatched in tests) --------------------------------
def _health(cfg: Config) -> bool:
    try:
        r = httpx.get(f"{cfg.base_url}/health", timeout=2.0, trust_env=False)
        return r.status_code == 200 and r.json().get("status") == "ok"
    except (httpx.HTTPError, ValueError):
        return False


def _available_gb() -> float:
    return psutil.virtual_memory().available / 1024**3


def build_args(cfg: Config, prof: Profile) -> list[str]:
    # --sleep-idle-seconds frees the model's VRAM/RAM even if no local-coder watchdog is alive any more;
    # the server wakes up by itself (~6s) on the next request.
    return [str(cfg.llama_bin), "-m", str(prof.model), "--host", cfg.host, "--port", str(cfg.port),
            *cfg.common_args, "--sleep-idle-seconds", str(cfg.idle_minutes * 60)]


def build_env(prof: Profile) -> dict[str, str]:
    return {**os.environ, **prof.env}


def _spawn(cfg: Config, prof: Profile):
    cfg.state_dir.mkdir(parents=True, exist_ok=True)
    log = open(cfg.state_dir / "server.log", "ab")
    return subprocess.Popen(build_args(cfg, prof), env=build_env(prof), stdout=subprocess.DEVNULL, stderr=log, stdin=subprocess.DEVNULL,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def _wait_healthy(cfg: Config, proc, timeout_s: int = 180) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if proc.poll() is not None:
            return False
        if _health(cfg):
            return True
        time.sleep(1)
    return False


def _stop_pid(pid: int) -> None:
    try:
        p = psutil.Process(pid)
        if "llama-server" in p.name().lower():
            p.kill()
            p.wait(10)
    except (psutil.NoSuchProcess, psutil.TimeoutExpired):
        pass


# ---- server.json ------------------------------------------------------------
def _server_json(cfg: Config) -> Path:
    return cfg.state_dir / "server.json"


def _read_server_json(cfg: Config) -> dict | None:
    try:
        return json.loads(_server_json(cfg).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# ---- profile choice ---------------------------------------------------------
def _by_size(cfg: Config) -> list[Profile]:
    return sorted(cfg.profiles.values(), key=lambda p: p.min_free_gb, reverse=True)


def choose_profile(cfg: Config, available_gb: float, forced: str | None = None) -> tuple[str, str]:
    if forced:
        if forced not in cfg.profiles:
            raise ServerError(f"unknown profile {forced!r}; known: {', '.join(cfg.profiles)}")
        need = cfg.profiles[forced].min_free_gb
        note = f"profile {forced} forced"
        if available_gb < need:
            note += f" (warning: available memory {available_gb:.1f}GB < required {need:g}GB)"
        return forced, note
    default = cfg.profiles[cfg.default_profile]
    if available_gb >= default.min_free_gb:
        return default.name, f"profile {default.name} (available memory {available_gb:.1f}GB)"
    for p in _by_size(cfg):
        if p.min_free_gb <= available_gb:
            return p.name, (f"fell back to {p.name}: available memory {available_gb:.1f}GB "
                            f"< {default.min_free_gb:g}GB needed by {default.name}")
    raise ServerError(f"not enough memory for any profile: available {available_gb:.1f}GB, "
                      f"smallest profile needs {min(p.min_free_gb for p in cfg.profiles.values()):g}GB")


# ---- main entry -------------------------------------------------------------
def ensure_server(cfg: Config, forced_profile: str | None = None) -> ServerInfo:
    with file_lock(cfg.state_dir, "start.lock", wait_s=400):
        if _health(cfg):
            sj = _read_server_json(cfg) or {}
            _start_watchdog(cfg)
            return ServerInfo(sj.get("profile", "external"), cfg.base_url, sj.get("pid"), False, "reused running server")

        avail = _available_gb()
        first, note = choose_profile(cfg, avail, forced_profile)
        candidates = [cfg.profiles[first]] + [
            p for p in _by_size(cfg) if p.min_free_gb < cfg.profiles[first].min_free_gb and p.min_free_gb <= avail
        ]
        for prof in candidates:
            for _attempt in range(2):
                proc = _spawn(cfg, prof)
                if _wait_healthy(cfg, proc):
                    cfg.state_dir.mkdir(parents=True, exist_ok=True)
                    _server_json(cfg).write_text(json.dumps({"profile": prof.name, "pid": proc.pid}), encoding="utf-8")
                    touch_last_used(cfg.state_dir)
                    _start_watchdog(cfg)
                    return ServerInfo(prof.name, cfg.base_url, proc.pid, True, note)
                try:
                    proc.kill()
                except Exception:  # noqa: BLE001
                    pass
            note += f"; {prof.name} failed to load twice"
        raise ServerError(f"llama-server could not start ({note}); see {cfg.state_dir / 'server.log'}")


def stop_server(cfg: Config) -> bool:
    sj = _read_server_json(cfg)
    if not sj:
        return False
    _stop_pid(int(sj["pid"]))
    _server_json(cfg).unlink(missing_ok=True)
    return True


def idle_check(cfg: Config, now: float | None = None) -> bool:
    """Stop the server recorded in server.json if it has been idle too long. Returns True if stopped."""
    now = time.time() if now is None else now
    if not _read_server_json(cfg):
        return False
    if now - read_last_used(cfg.state_dir) <= cfg.idle_minutes * 60:
        return False
    return stop_server(cfg)


_watchdog_started = False


def _start_watchdog(cfg: Config) -> None:
    global _watchdog_started
    if _watchdog_started:
        return
    _watchdog_started = True

    def loop():
        while True:
            time.sleep(30)
            try:
                idle_check(cfg)
            except Exception:  # noqa: BLE001
                pass

    threading.Thread(target=loop, name="local-coder-idle", daemon=True).start()
