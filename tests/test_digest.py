import sys
from dataclasses import replace

from fakes import FakeClient
from local_coder.tools.digest import digest

PY = f'"{sys.executable}"'


def test_digest_passthrough_small(cfg, tmp_path):
    client = FakeClient()
    r = digest(client, cfg, tmp_path, cmd=f'{PY} -c "print(123)"')
    assert r["passthrough"] is True and "123" in r["result"] and r["exit_code"] == 0
    assert client.calls == []


def test_digest_text_input_summarized(cfg, tmp_path):
    reply = {"ok": False, "failures": [{"id": "t1", "reason": "boom", "location": "a.py:1"}], "summary": "1 failed"}
    client = FakeClient([reply])
    cfg = replace(cfg, digest_passthrough_tokens=5)
    r = digest(client, cfg, tmp_path, text="x" * 600, focus="failures")
    assert r["passthrough"] is False and r["result"] == reply
    assert client.calls[0][2] is False  # think off
    assert "failures" in client.all_text()


def test_digest_runs_cmd_and_summarizes(cfg, tmp_path):
    client = FakeClient([{"ok": False, "failures": [], "summary": "s"}])
    cfg = replace(cfg, digest_passthrough_tokens=5)
    r = digest(client, cfg, tmp_path, cmd=f'{PY} -c "print(\'E\' * 300); raise SystemExit(2)"')
    assert r["exit_code"] == 2 and len(client.calls) == 1 and "EEEE" in client.all_text()


def test_digest_truncates_keeping_tail(cfg, tmp_path):
    client = FakeClient([{"ok": False, "failures": [], "summary": "s"}])
    cfg = replace(cfg, digest_passthrough_tokens=5, input_budget_tokens=200)
    text = "HEAD" + "m" * 5000 + "TAILMARK"
    digest(client, cfg, tmp_path, text=text)
    sent = client.all_text()
    assert "TAILMARK" in sent and "HEAD" in sent and "truncated" in sent and len(sent) < 2000


def test_digest_requires_input(cfg, tmp_path):
    r = digest(FakeClient(), cfg, tmp_path)
    assert "error" in r
