"""Load config.toml into a typed Config."""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_ROOT / "config.toml"


@dataclass(frozen=True)
class Profile:
    name: str
    model: Path
    min_free_gb: float
    env: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Config:
    llama_bin: Path
    host: str
    port: int
    common_args: list[str]
    profiles: dict[str, Profile]
    default_profile: str
    idle_minutes: int
    input_budget_tokens: int
    json_retries: int
    max_attempts: int
    cmd_timeout_s: int
    digest_passthrough_tokens: int
    deny_patterns: list[str]
    state_dir: Path

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"


def _default_state_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(base) / "local-coder"


def load_config(path: Path | None = None) -> Config:
    path = Path(path) if path else Path(os.environ.get("LOCAL_CODER_CONFIG", DEFAULT_CONFIG))
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    profiles = {
        name: Profile(name=name, model=Path(p["model"]), min_free_gb=float(p["min_free_gb"]),
                      env={k: str(v) for k, v in p.get("env", {}).items()})
        for name, p in raw["profiles"].items()
    }
    if raw["default_profile"] not in profiles:
        raise ValueError(f"default_profile {raw['default_profile']!r} not in profiles")
    state_dir = Path(raw["state_dir"]) if raw.get("state_dir") else _default_state_dir()
    return Config(
        llama_bin=Path(raw["llama_bin"]),
        host=raw["host"],
        port=int(raw["port"]),
        common_args=[str(a) for a in raw["common_args"]],
        profiles=profiles,
        default_profile=raw["default_profile"],
        idle_minutes=int(raw["idle_minutes"]),
        input_budget_tokens=int(raw["input_budget_tokens"]),
        json_retries=int(raw["json_retries"]),
        max_attempts=int(raw["max_attempts"]),
        cmd_timeout_s=int(raw["cmd_timeout_s"]),
        digest_passthrough_tokens=int(raw["digest_passthrough_tokens"]),
        deny_patterns=list(raw["deny_patterns"]),
        state_dir=state_dir,
    )
