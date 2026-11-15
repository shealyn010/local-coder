from dataclasses import replace

from fakes import FakeClient
from local_coder.tools.read import read


def answer(text="ans", sources=("a.py",)):
    return {"answer": text, "sources": list(sources)}


def test_read_single_shot(cfg, tmp_path):
    (tmp_path / "a.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("x = 2\n", encoding="utf-8")
    client = FakeClient([answer()])
    r = read(client, cfg, tmp_path, ["a.py", "b.py"], "what does f return?")
    assert r["chunks"] == 1 and r["answer"] == "ans" and len(client.calls) == 1
    sent = client.all_text()
    assert "1| def f():" in sent and "=== b.py ===" in sent and "what does f return?" in sent
    assert client.calls[0][2] is False


def test_read_directory(cfg, tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg/m.py").write_text("y = 1\n", encoding="utf-8")
    client = FakeClient([answer()])
    read(client, cfg, tmp_path, ["pkg"], "q")
    assert "=== pkg/m.py ===" in client.all_text()


def test_read_map_reduce(cfg, tmp_path):
    for i in range(6):
        (tmp_path / f"f{i}.py").write_text(f"# file {i}\n" + "v = 1\n" * 60, encoding="utf-8")
    cfg = replace(cfg, input_budget_tokens=400)

    def reply(messages):
        txt = messages[-1]["content"]
        if "Notes from parts" in txt:
            return answer("final")
        return {"points": [{"text": "pt", "source": "f0.py:1"}]}

    client = FakeClient(reply_fn=reply)
    r = read(client, cfg, tmp_path, ["."], "q")
    assert r["chunks"] > 1 and r["answer"] == "final"
    assert len(client.calls) == r["chunks"] + 1


def test_read_splits_one_huge_file(cfg, tmp_path):
    (tmp_path / "big.py").write_text("z = 0\n" * 2000, encoding="utf-8")
    cfg = replace(cfg, input_budget_tokens=500)
    client = FakeClient(reply_fn=lambda m: answer("f") if "Notes from parts" in m[-1]["content"] else {"points": []})
    r = read(client, cfg, tmp_path, ["big.py"], "q")
    assert r["chunks"] > 1


def test_read_skips(cfg, tmp_path):
    (tmp_path / "ok.py").write_text("ok = 1\n", encoding="utf-8")
    (tmp_path / ".env").write_text("SECRET=topsecret\n", encoding="utf-8")
    (tmp_path / "img.bin").write_bytes(b"\x00\x01\x02" * 100)
    (tmp_path / "huge.txt").write_bytes(b"a" * (3 * 1024 * 1024))
    client = FakeClient([answer()])
    r = read(client, cfg, tmp_path, ["."], "q")
    skipped = {s["path"]: s["reason"] for s in r["skipped"]}
    assert ".env" in skipped and "img.bin" in skipped and "huge.txt" in skipped
    assert "topsecret" not in client.all_text()


def test_read_bad_path_reported(cfg, tmp_path):
    client = FakeClient([answer()])
    (tmp_path / "ok.py").write_text("ok = 1\n", encoding="utf-8")
    r = read(client, cfg, tmp_path, ["ok.py", "../outside.py", "missing.py"], "q")
    reasons = {s["path"] for s in r["skipped"]}
    assert "../outside.py" in reasons and "missing.py" in reasons
