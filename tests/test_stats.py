from local_coder.stats import log_job, summary


def test_log_and_summary(tmp_path):
    assert summary(tmp_path) == {"jobs": 0, "prompt_tokens": 0, "gen_tokens": 0}
    log_job(tmp_path, {"tool": "read", "local_tokens": {"prompt": 100, "gen": 10}})
    log_job(tmp_path, {"tool": "implement", "local_tokens": {"prompt": 50, "gen": 5}})
    assert summary(tmp_path) == {"jobs": 2, "prompt_tokens": 150, "gen_tokens": 15}
    assert (tmp_path / ".local-coder/log.jsonl").read_text(encoding="utf-8").count("\n") == 2
