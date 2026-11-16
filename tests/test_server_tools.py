import asyncio
import json

import pytest

from local_coder import llm, server
from local_coder.server_mgr import ServerError

EXPECTED = {
    "local_implement": {"spec", "files", "test_cmd", "context_files", "max_attempts", "root", "profile"},
    "local_read": {"paths", "question", "max_answer_words", "root", "remember", "profile"},
    "local_digest": {"cmd", "text", "focus", "root", "profile"},
    "local_revert": {"job_id", "root"},
    "local_status": {"root"},
    "local_memory": {"action", "name", "content", "description", "sources", "root"},
}


def call(name, args):
    res = asyncio.run(server.app.call_tool(name, args))
    if getattr(res, "structuredContent", None):
        sc = res.structuredContent
        return sc.get("result", sc) if set(sc) == {"result"} else sc
    return json.loads(res.content[0].text)


def test_tools_listed_with_params():
    tools = {t.name: t for t in asyncio.run(server.app.list_tools())}
    assert set(tools) == set(EXPECTED)
    for name, params in EXPECTED.items():
        schema = getattr(tools[name], "input_schema", None) or tools[name].inputSchema
        assert set(schema["properties"]) == params, name
        assert len(tools[name].description) > 80, name


def test_revert_unknown_job_is_error(tmp_path):
    r = call("local_revert", {"job_id": "nope", "root": str(tmp_path)})
    assert r["status"] == "error" and "nope" in r["error"]


@pytest.mark.parametrize("name,args", [
    ("local_implement", {"spec": "s", "files": ["a.py"], "test_cmd": "echo"}),
    ("local_read", {"paths": ["a.py"], "question": "q"}),
    ("local_digest", {"text": "x" * 20000}),
])
def test_server_error_becomes_status_error(monkeypatch, tmp_path, cfg, name, args):
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    monkeypatch.setattr(server, "load_config", lambda: cfg)

    def boom(cfg, forced_profile=None):
        raise ServerError("not enough memory: available 5.0GB")

    monkeypatch.setattr(llm, "ensure_server", boom)
    r = call(name, {**args, "root": str(tmp_path)})
    assert r["status"] == "error" and "5.0GB" in r["error"]


def test_memory_tool_roundtrip(tmp_path, monkeypatch, cfg):
    monkeypatch.setattr(server, "load_config", lambda: cfg)
    root = str(tmp_path)
    assert call("local_memory", {"action": "save", "name": "k", "content": "c", "description": "d", "root": root})["status"] == "ok"
    listed = call("local_memory", {"action": "list", "root": root})
    assert listed["items"][0]["name"] == "k"
    assert call("local_memory", {"action": "get", "name": "k", "root": root})["content"].strip() == "c"
    assert call("local_memory", {"action": "save", "name": "Bad Name", "content": "c", "description": "d", "root": root})["status"] == "error"
    assert call("local_memory", {"action": "delete", "name": "k", "root": root})["status"] == "ok"


def test_status_offline(tmp_path, monkeypatch, cfg):
    from local_coder import server_mgr
    monkeypatch.setattr(server, "load_config", lambda: cfg)
    monkeypatch.setattr(server_mgr, "_health", lambda cfg: False)
    r = call("local_status", {"root": str(tmp_path)})
    assert r["server_online"] is False and "available_memory_gb" in r and r["usage"]["jobs"] == 0


def test_codex_sandbox_root_rejected(monkeypatch, cfg):
    monkeypatch.setattr(server, "load_config", lambda: cfg)
    bad = r"C:\Users\u\AppData\Local\Packages\OpenAI.Codex_x\AC\#!sandbox.{1}\Temp\proj"
    r = call("local_read", {"paths": ["a.py"], "question": "q", "root": bad})
    assert r["status"] == "error" and "sandbox" in r["error"]


@pytest.mark.parametrize("tool,target,args", [
    ("local_read", "read", {"paths": ["a.py"], "question": "q"}),
    ("local_digest", "digest", {"text": "x"}),
])
def test_failed_read_digest_logged_with_tokens(monkeypatch, cfg, tmp_path, tool, target, args):
    from local_coder.llm import LLMError
    from local_coder.stats import summary
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    monkeypatch.setattr(server, "load_config", lambda: cfg)

    def boom(client, *a, **k):
        client.totals["prompt"] += 300
        client.totals["gen"] += 20
        client.totals["calls"] += 1
        raise LLMError("model did not return valid JSON after 3 tries")

    monkeypatch.setattr(server, target, boom)
    r = call(tool, {**args, "root": str(tmp_path)})
    assert r["status"] == "error"
    assert summary(tmp_path) == {"jobs": 1, "prompt_tokens": 300, "gen_tokens": 20}
