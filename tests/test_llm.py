import json

import httpx
import pytest

from local_coder import llm
from local_coder.server_mgr import ServerInfo


def make_client(cfg, monkeypatch, replies):
    """replies: list of assistant content strings, returned in order."""
    seen = []

    def handler(request: httpx.Request):
        body = json.loads(request.content)
        seen.append(body)
        content = replies.pop(0)
        return httpx.Response(200, json={
            "choices": [{"message": {"content": content, "reasoning_content": "thought"}, "finish_reason": "stop"}],
            "timings": {"prompt_n": 100, "predicted_n": 20},
        })

    monkeypatch.setattr(llm, "ensure_server", lambda cfg, forced_profile=None: ServerInfo("quality", cfg.base_url, 1, True, "n"))
    client = llm.LlamaClient(cfg, transport=httpx.MockTransport(handler))
    return client, seen


def test_think_flag_and_sampling(cfg, monkeypatch):
    client, seen = make_client(cfg, monkeypatch, ["a", "b"])
    r = client.chat([{"role": "user", "content": "hi"}], think=True)
    client.chat([{"role": "user", "content": "hi"}], think=False)
    assert r.content == "a" and r.reasoning == "thought" and r.finish == "stop"
    assert seen[0]["chat_template_kwargs"]["enable_thinking"] is True
    assert (seen[0]["temperature"], seen[0]["top_p"], seen[0]["top_k"]) == (0.6, 0.95, 20)
    assert seen[1]["chat_template_kwargs"]["enable_thinking"] is False
    assert (seen[1]["temperature"], seen[1]["top_p"], seen[1]["top_k"]) == (0.7, 0.8, 20)
    assert client.last_profile == "quality"


def test_json_schema_sent_and_retry_then_ok(cfg, monkeypatch):
    client, seen = make_client(cfg, monkeypatch, ["not json", '{"ok": true}'])
    data, res = client.chat_json([{"role": "user", "content": "x"}], {"type": "object"}, think=False)
    assert data == {"ok": True} and len(seen) == 2
    assert seen[0]["response_format"]["type"] == "json_schema"
    assert "not valid JSON" in seen[1]["messages"][-1]["content"]


def test_json_retry_exhausted(cfg, monkeypatch):
    client, _ = make_client(cfg, monkeypatch, ["bad", "bad", "bad"])
    with pytest.raises(llm.LLMError):
        client.chat_json([{"role": "user", "content": "x"}], {"type": "object"}, think=False)


def test_totals_accumulate(cfg, monkeypatch):
    client, _ = make_client(cfg, monkeypatch, ["a", "b"])
    client.chat([{"role": "user", "content": "1"}], think=False)
    client.chat([{"role": "user", "content": "2"}], think=False)
    assert client.totals == {"prompt": 200, "gen": 40, "calls": 2}


def test_touches_last_used(cfg, monkeypatch):
    from local_coder.state import read_last_used
    client, _ = make_client(cfg, monkeypatch, ["a"])
    client.chat([{"role": "user", "content": "1"}], think=False)
    assert read_last_used(cfg.state_dir) > 0


def test_estimate_tokens():
    assert llm.estimate_tokens("abcdef") == 3


def test_last_used_touched_before_request(cfg, monkeypatch):
    """The idle watchdog must never see a stale last_used while a request is in flight."""
    import time
    from local_coder.state import read_last_used
    seen = []

    def handler(request):
        seen.append(read_last_used(cfg.state_dir))
        return httpx.Response(200, json={"choices": [{"message": {"content": "a"}, "finish_reason": "stop"}],
                                         "timings": {}})

    monkeypatch.setattr(llm, "ensure_server", lambda cfg, forced_profile=None: ServerInfo("compact", cfg.base_url, 1, True, "n"))
    client = llm.LlamaClient(cfg, transport=httpx.MockTransport(handler))
    t0 = time.time()
    client.chat([{"role": "user", "content": "x"}], think=False)
    assert seen and seen[0] >= t0 - 1


def test_heartbeat_during_long_request(cfg, monkeypatch):
    import time
    from local_coder.state import read_last_used
    monkeypatch.setattr(llm, "HEARTBEAT_S", 0.2)
    seen = []

    def handler(request):
        first = read_last_used(cfg.state_dir)
        time.sleep(1.0)
        seen.append(read_last_used(cfg.state_dir) - first)
        return httpx.Response(200, json={"choices": [{"message": {"content": "a"}, "finish_reason": "stop"}],
                                         "timings": {}})

    monkeypatch.setattr(llm, "ensure_server", lambda cfg, forced_profile=None: ServerInfo("compact", cfg.base_url, 1, True, "n"))
    llm.LlamaClient(cfg, transport=httpx.MockTransport(handler)).chat([{"role": "user", "content": "x"}], think=False)
    assert seen[0] > 0.5  # last_used kept moving while the request was in flight
