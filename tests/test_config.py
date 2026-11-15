from local_coder.config import load_config


def test_load_default_config():
    cfg = load_config()
    assert cfg.default_profile == "quality"
    assert cfg.profiles["quality"].min_free_gb == 16
    assert cfg.profiles["compact"].min_free_gb == 8
    assert cfg.profiles["quality"].model.name == "Qwen3.6-35B-A3B-APEX-MTP-I-Quality.gguf"
    assert cfg.port == 8080 and cfg.host == "127.0.0.1"
    assert cfg.idle_minutes == 10 and cfg.max_attempts == 3 and cfg.json_retries == 3
    assert cfg.input_budget_tokens == 24000 and cfg.cmd_timeout_s == 300
    assert cfg.digest_passthrough_tokens == 2000
    assert "--load-mode" in cfg.common_args and "2048" in cfg.common_args
    assert ".env" in cfg.deny_patterns
    assert cfg.state_dir.name == "local-coder"


def test_load_custom_path(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text(
        """
llama_bin = "x.exe"
host = "127.0.0.1"
port = 9999
common_args = []
default_profile = "a"
idle_minutes = 1
input_budget_tokens = 100
json_retries = 1
max_attempts = 1
cmd_timeout_s = 5
digest_passthrough_tokens = 10
deny_patterns = []
state_dir = "STATE"
[profiles.a]
model = "m.gguf"
min_free_gb = 1
""",
        encoding="utf-8",
    )
    cfg = load_config(p)
    assert cfg.port == 9999 and cfg.profiles["a"].min_free_gb == 1
    assert str(cfg.state_dir).endswith("STATE")
