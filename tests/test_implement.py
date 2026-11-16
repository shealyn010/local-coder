import sys

from fakes import FakeClient
from local_coder.jobs import Job
from local_coder.state import job_lock
from local_coder.tools.implement import implement

PY = f'"{sys.executable}"'


def check_cmd(needle, path="a.py"):
    return f"{PY} -c \"import pathlib,sys; t=pathlib.Path('{path}').read_text(); print('content:', t); sys.exit(0 if '{needle}' in t else 1)\""


def edit(search, replace, path="a.py"):
    return {"edits": [{"path": path, "search": search, "replace": replace}], "new_files": [], "notes": "n"}


def setup(tmp_path, text="x = 1\n"):
    (tmp_path / "a.py").write_text(text, encoding="utf-8")


def test_passes_first_try(cfg, tmp_path):
    setup(tmp_path)
    client = FakeClient([edit("x = 1", "x = 2")])
    r = implement(client, cfg, tmp_path, "set x to 2", ["a.py"], check_cmd("x = 2"))
    assert r["status"] == "passed" and r["attempts"] == 1
    assert "+x = 2" in r["diff"] and r["job_id"]
    assert client.calls[0][2] is True  # thinking on
    sent = client.all_text()
    assert "set x to 2" in sent and "x = 1" in sent and "=== a.py ===" in sent


def test_fix_after_test_failure(cfg, tmp_path):
    setup(tmp_path)
    client = FakeClient([edit("x = 1", "x = 3"), edit("x = 3", "x = 2")])
    r = implement(client, cfg, tmp_path, "set x to 2", ["a.py"], check_cmd("x = 2"))
    assert r["status"] == "passed" and r["attempts"] == 2
    second = "\n".join(m["content"] for m in client.calls[1][0])
    assert "Tests failed" in second and "x = 3" in second


def test_bad_edit_counts_as_attempt(cfg, tmp_path):
    setup(tmp_path)
    client = FakeClient([edit("nope", "x = 2"), edit("x = 1", "x = 2")])
    r = implement(client, cfg, tmp_path, "s", ["a.py"], check_cmd("x = 2"))
    assert r["status"] == "passed" and r["attempts"] == 2
    assert "could not be applied" in "\n".join(m["content"] for m in client.calls[1][0])


def test_gives_up_and_keeps_changes(cfg, tmp_path):
    setup(tmp_path)
    client = FakeClient([edit("x = 1", "x = 3"), edit("x = 3", "x = 4"), edit("x = 4", "x = 5")])
    r = implement(client, cfg, tmp_path, "s", ["a.py"], check_cmd("x = 2"))
    assert r["status"] == "failed" and r["attempts"] == 3
    assert (tmp_path / "a.py").read_text(encoding="utf-8") == "x = 5\n"
    Job.load(tmp_path, r["job_id"], cfg.deny_patterns).revert()
    assert (tmp_path / "a.py").read_text(encoding="utf-8") == "x = 1\n"


def test_busy(cfg, tmp_path):
    setup(tmp_path)
    client = FakeClient([edit("x = 1", "x = 2")])
    with job_lock(cfg.state_dir):
        r = implement(client, cfg, tmp_path, "s", ["a.py"], check_cmd("x = 2"))
    assert r["status"] == "busy" and client.calls == []
    assert (tmp_path / "a.py").read_text(encoding="utf-8") == "x = 1\n"


def test_rejects_write_outside_files(cfg, tmp_path):
    setup(tmp_path)
    (tmp_path / "b.py").write_text("y = 1\n", encoding="utf-8")
    client = FakeClient([edit("y = 1", "y = 9", path="b.py"), edit("x = 1", "x = 2")])
    r = implement(client, cfg, tmp_path, "s", ["a.py"], check_cmd("x = 2"))
    assert r["status"] == "passed"
    assert (tmp_path / "b.py").read_text(encoding="utf-8") == "y = 1\n"


def test_length_finish_feedback(cfg, tmp_path):
    setup(tmp_path)
    client = FakeClient([edit("x = 1", "x = 2"), edit("x = 1", "x = 2")], finish="length")
    r = implement(client, cfg, tmp_path, "s", ["a.py"], check_cmd("x = 2"), max_attempts=2)
    assert r["status"] == "failed"
    assert "too long" in "\n".join(m["content"] for m in client.calls[1][0])


def test_context_files_included(cfg, tmp_path):
    setup(tmp_path)
    (tmp_path / "ref.py").write_text("REFERENCE_MARK = 1\n", encoding="utf-8")
    client = FakeClient([edit("x = 1", "x = 2")])
    implement(client, cfg, tmp_path, "s", ["a.py"], check_cmd("x = 2"), context_files=["ref.py"])
    assert "REFERENCE_MARK" in client.all_text()


def test_bad_path_is_error(cfg, tmp_path):
    r = implement(FakeClient([]), cfg, tmp_path, "s", ["../x.py"], "echo")
    assert r["status"] == "error" and "x.py" in r["error"]


def test_logs_job(cfg, tmp_path):
    from local_coder.stats import summary
    setup(tmp_path)
    implement(FakeClient([edit("x = 1", "x = 2")]), cfg, tmp_path, "s", ["a.py"], check_cmd("x = 2"))
    assert summary(tmp_path)["jobs"] == 1


def test_failed_job_is_logged_with_tokens(cfg, tmp_path):
    import pytest
    from local_coder.llm import LLMError
    from local_coder.stats import summary
    setup(tmp_path)

    class Broken(FakeClient):
        def chat_json(self, messages, schema, think, max_tokens=16000):
            self.totals["prompt"] += 500
            self.totals["gen"] += 70
            raise LLMError("model did not return valid JSON after 3 tries")

    with pytest.raises(LLMError):
        implement(Broken([]), cfg, tmp_path, "s", ["a.py"], "echo")
    log = (tmp_path / ".local-coder" / "log.jsonl").read_text(encoding="utf-8")
    assert '"status": "error"' in log and "valid JSON" in log
    assert summary(tmp_path) == {"jobs": 1, "prompt_tokens": 500, "gen_tokens": 70}
