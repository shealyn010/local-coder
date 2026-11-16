import json
import time
from dataclasses import replace
from pathlib import Path

import pytest

from local_coder import server_mgr as sm
from local_coder.config import Profile
from local_coder.state import touch_last_used


class FakeProc:
    _next = 1000

    def __init__(self, ok):
        FakeProc._next += 1
        self.pid = FakeProc._next
        self.ok = ok
        self.killed = False

    def poll(self):
        return None if self.ok else 1

    def kill(self):
        self.killed = True


@pytest.fixture
def cfg_q(cfg):
    """Config with an extra, larger default profile, to exercise the fallback path."""
    big = Profile("quality", Path("big.gguf"), 16, {"GGML_CUDA_NO_PINNED": "1"})
    return replace(cfg, profiles={**cfg.profiles, "quality": big}, default_profile="quality")


def test_default_profile_is_compact(cfg):
    assert sm.choose_profile(cfg, 30.0)[0] == "compact"


def test_choose_default_when_enough(cfg_q):
    assert sm.choose_profile(cfg_q, 18.0)[0] == "quality"


def test_choose_fallback(cfg_q):
    name, note = sm.choose_profile(cfg_q, 10.0)
    assert name == "compact" and "10.0" in note


def test_choose_none(cfg):
    with pytest.raises(sm.ServerError):
        sm.choose_profile(cfg, 5.0)


def test_choose_forced_warns(cfg_q):
    name, note = sm.choose_profile(cfg_q, 10.0, forced="quality")
    assert name == "quality" and "warning" in note.lower()


def test_reuse_running_server(cfg, monkeypatch):
    monkeypatch.setattr(sm, "_health", lambda cfg: True)
    monkeypatch.setattr(sm, "_spawn", lambda cfg, prof: pytest.fail("must not spawn"))
    cfg.state_dir.mkdir(parents=True)
    (cfg.state_dir / "server.json").write_text(json.dumps({"profile": "compact", "pid": 42}))
    info = sm.ensure_server(cfg)
    assert info.profile == "compact" and info.pid == 42 and "reused" in info.note


def test_reuse_external_server(cfg, monkeypatch):
    monkeypatch.setattr(sm, "_health", lambda cfg: True)
    assert sm.ensure_server(cfg).profile == "external"


def _fake_start(monkeypatch, outcomes, avail=18.0):
    spawned = []

    def spawn(cfg, prof):
        p = FakeProc(outcomes.pop(0))
        spawned.append((prof.name, p))
        return p

    healthy = {"v": False}
    monkeypatch.setattr(sm, "_health", lambda cfg: healthy["v"])
    monkeypatch.setattr(sm, "_available_gb", lambda: avail)
    monkeypatch.setattr(sm, "_spawn", spawn)
    monkeypatch.setattr(sm, "_wait_healthy", lambda cfg, proc, timeout_s=180: proc.ok)
    monkeypatch.setattr(sm, "_start_watchdog", lambda cfg: None)
    return spawned


def test_start_default_profile(cfg_q, monkeypatch):
    cfg = cfg_q
    spawned = _fake_start(monkeypatch, [True])
    info = sm.ensure_server(cfg)
    assert info.profile == "quality" and info.owned
    assert json.loads((cfg.state_dir / "server.json").read_text())["profile"] == "quality"
    assert [s[0] for s in spawned] == ["quality"]


def test_retry_then_fallback(cfg_q, monkeypatch):
    spawned = _fake_start(monkeypatch, [False, False, True])
    info = sm.ensure_server(cfg_q)
    assert [s[0] for s in spawned] == ["quality", "quality", "compact"]
    assert info.profile == "compact" and "quality" in info.note
    assert spawned[0][1].killed and spawned[1][1].killed


def test_all_fail_raises(cfg, monkeypatch):
    _fake_start(monkeypatch, [False, False, False, False])
    with pytest.raises(sm.ServerError):
        sm.ensure_server(cfg)


def test_idle_check_stops_recorded_server(cfg, monkeypatch):
    cfg.state_dir.mkdir(parents=True)
    (cfg.state_dir / "server.json").write_text(json.dumps({"profile": "quality", "pid": 4242}))
    stopped = []
    monkeypatch.setattr(sm, "_stop_pid", lambda pid: stopped.append(pid))
    touch_last_used(cfg.state_dir)
    assert sm.idle_check(cfg, now=time.time() + 60) is False
    assert sm.idle_check(cfg, now=time.time() + cfg.idle_minutes * 60 + 5) is True
    assert stopped == [4242] and not (cfg.state_dir / "server.json").exists()


def test_build_args_include_sleep_idle(cfg):
    args = sm.build_args(cfg, cfg.profiles["compact"])
    i = args.index("--sleep-idle-seconds")
    assert args[i + 1] == str(cfg.idle_minutes * 60)
    assert args[args.index("-m") + 1].endswith("I-Compact.gguf")
    assert args[args.index("--port") + 1] == str(cfg.port)


def test_profile_env_passed_to_server(cfg_q):
    env = sm.build_env(cfg_q.profiles["quality"])
    assert env["GGML_CUDA_NO_PINNED"] == "1" and "PATH" in env


def test_idle_check_does_not_stop_on_unreadable_last_used(cfg, monkeypatch):
    cfg.state_dir.mkdir(parents=True)
    (cfg.state_dir / "server.json").write_text(json.dumps({"profile": "compact", "pid": 4242}))
    (cfg.state_dir / "last_used").write_text("", encoding="utf-8")
    stopped = []
    monkeypatch.setattr(sm, "_stop_pid", lambda pid: stopped.append(pid))
    assert sm.idle_check(cfg) is False and stopped == []
