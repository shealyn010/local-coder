import sys
import time

import pytest

from fakes import FakeClient
from local_coder.memory import MemoryStore
from local_coder.tools.implement import implement
from local_coder.tools.read import read

DENY = [".env", "*.pem", "*.key", ".ssh", "AppData", ".git"]
PY = f'"{sys.executable}"'


def test_save_list_get(tmp_path):
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    m = MemoryStore(tmp_path, DENY)
    m.save("test-entry", "Tests live in tests/.", "where tests are", ["a.py"])
    items = m.list()
    assert items[0]["name"] == "test-entry" and items[0]["stale"] is False
    assert m.get("test-entry").strip() == "Tests live in tests/."
    index = (tmp_path / ".local-coder/memory/MEMORY.md").read_text(encoding="utf-8")
    assert "- [test-entry](test-entry.md) — where tests are" in index


def test_overwrite_updates(tmp_path):
    m = MemoryStore(tmp_path, DENY)
    m.save("k", "v1", "d")
    m.save("k", "v2", "d2")
    assert m.get("k").strip() == "v2" and len(m.list()) == 1 and m.list()[0]["description"] == "d2"


def test_stale_when_source_changes(tmp_path):
    src = tmp_path / "a.py"
    src.write_text("x = 1\n", encoding="utf-8")
    m = MemoryStore(tmp_path, DENY)
    m.save("fact", "FACT_BODY", "about a", ["a.py"])
    assert "FACT_BODY" in m.context_for(["a.py"])
    src.write_text("x = 2\n", encoding="utf-8")
    assert m.list()[0]["stale"] is True
    assert "FACT_BODY" not in m.context_for(["a.py"])


def test_rejects_secrets(tmp_path):
    m = MemoryStore(tmp_path, DENY)
    with pytest.raises(ValueError):
        m.save("k", "token sk-abc123", "d")
    with pytest.raises(ValueError):
        m.save("k", "-----BEGIN RSA PRIVATE KEY-----", "d")
    with pytest.raises(ValueError):
        m.save("k", "ok", "d", [".env"])


@pytest.mark.parametrize("name", ["../x", "A B", "", "a" * 61, "x.md"])
def test_bad_name(tmp_path, name):
    with pytest.raises(ValueError):
        MemoryStore(tmp_path, DENY).save(name, "c", "d")


def test_delete_and_missing(tmp_path):
    m = MemoryStore(tmp_path, DENY)
    m.save("k", "c", "d")
    m.delete("k")
    assert m.list() == []
    with pytest.raises(FileNotFoundError):
        m.get("k")


def test_context_budget(tmp_path):
    (tmp_path / "a.py").write_text("x\n", encoding="utf-8")
    m = MemoryStore(tmp_path, DENY)
    for i in range(5):
        m.save(f"m{i}", f"BODY{i} " + "w" * 900, f"d{i}", ["a.py"])
        time.sleep(0.01)
    ctx = m.context_for(["a.py"], budget_tokens=700)
    assert "BODY4" in ctx and "BODY0" not in ctx


def test_context_empty_without_memories(tmp_path):
    assert MemoryStore(tmp_path, DENY).context_for(["a.py"]) == ""


def test_read_remember_saves(cfg, tmp_path):
    (tmp_path / "api.py").write_text("def get(): ...\n", encoding="utf-8")
    client = FakeClient([{"answer": "one function get", "sources": ["api.py:1"], "memory_candidates": ["api has get"]}])
    m = MemoryStore(tmp_path, cfg.deny_patterns)
    r = read(client, cfg, tmp_path, ["api.py"], "what is in api?", memory=m, remember="api-layout")
    assert r["memory_candidates"] == ["api has get"]
    assert m.get("api-layout").strip() == "one function get"
    assert m.list()[0]["stale"] is False


def test_prompts_include_memory_index(cfg, tmp_path):
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    m = MemoryStore(tmp_path, cfg.deny_patterns)
    m.save("conv", "Use snake_case.", "naming convention", ["a.py"])
    client = FakeClient([
        {"answer": "a", "sources": [], "memory_candidates": []},
        {"edits": [{"path": "a.py", "search": "x = 1", "replace": "x = 2"}], "new_files": [], "notes": "",
         "memory_candidates": ["x is config"]},
    ])
    read(client, cfg, tmp_path, ["a.py"], "q", memory=m)
    r = implement(client, cfg, tmp_path, "s", ["a.py"], f'{PY} -c "pass"', memory=m)
    for msgs, schema, _ in client.calls:
        assert "naming convention" in msgs[0]["content"] and "Use snake_case." in msgs[0]["content"]
        assert "memory_candidates" in schema["properties"]
    assert r["memory_candidates"] == ["x is config"]
