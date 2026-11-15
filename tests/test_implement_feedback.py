import json
import sys

from fakes import FakeClient
from local_coder.tools.implement import failure_excerpt, implement, relevant_lines

PY = f'"{sys.executable}"'


def new_file(path, content):
    return {"edits": [], "new_files": [{"path": path, "content": content}], "notes": ""}


def test_attempts_archived(cfg, tmp_path):
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    client = FakeClient([{"edits": [{"path": "a.py", "search": "x = 1", "replace": "x = 3"}], "new_files": [], "notes": "n1"},
                         {"edits": [{"path": "a.py", "search": "x = 3", "replace": "x = 2"}], "new_files": [], "notes": "n2"}])
    cmd = f"{PY} -c \"import sys; sys.exit(0 if 'x = 2' in open('a.py').read() else 1)\""
    r = implement(client, cfg, tmp_path, "set x to 2", ["a.py"], cmd)
    d = tmp_path / ".local-coder" / "jobs" / r["job_id"]
    a1 = json.loads((d / "attempt_1.json").read_text(encoding="utf-8"))
    a2 = json.loads((d / "attempt_2.json").read_text(encoding="utf-8"))
    assert "set x to 2" in a1["prompt"] and a1["response"]["notes"] == "n1" and a1["test_exit_code"] == 1
    assert a2["test_exit_code"] == 0 and "feedback" in a2["prompt"].lower()


def test_failure_feedback_is_focused(cfg, tmp_path):
    bad = "def f():\n    return Task()\n"
    good = "def f():\n    return 1\n"
    client = FakeClient([new_file("pkg.py", bad),
                         {"edits": [{"path": "pkg.py", "search": "return Task()", "replace": "return 1"}], "new_files": [], "notes": ""}])
    cmd = f"{PY} -c \"import pkg; pkg.f()\""
    r = implement(client, cfg, tmp_path, "s", ["pkg.py"], cmd)
    assert r["status"] == "passed"
    second = client.calls[1][0][-1]["content"]
    assert "NameError: name 'Task' is not defined" in second   # raw error line, not a model summary
    assert "Relevant lines" in second and "2| " in second and "return Task()" in second
    assert "+++ b/pkg.py" not in second                         # no full diff of a newly created file
    assert "created: pkg.py" in second
    assert len(client.calls) == 2                                # no extra digest call between attempts


def test_modified_file_diff_still_shown(cfg, tmp_path):
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    client = FakeClient([{"edits": [{"path": "a.py", "search": "x = 1", "replace": "x = 3"}], "new_files": [], "notes": ""},
                         {"edits": [{"path": "a.py", "search": "x = 3", "replace": "x = 2"}], "new_files": [], "notes": ""}])
    cmd = f"{PY} -c \"import sys; sys.exit(0 if 'x = 2' in open('a.py').read() else 1)\""
    implement(client, cfg, tmp_path, "s", ["a.py"], cmd)
    assert "+x = 3" in client.calls[1][0][-1]["content"]


def test_failure_excerpt_keeps_tail_and_caps():
    out = "collected 50 items\n" + "." * 5000 + "\n=== FAILURES ===\nE   AssertionError: boom\nFAILED t.py::x\n"
    ex = failure_excerpt(out, max_chars=800)
    assert "AssertionError: boom" in ex and "FAILED t.py::x" in ex and len(ex) <= 900


def test_relevant_lines_from_traceback(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg/m.py").write_text("\n".join(f"line{i}" for i in range(1, 21)) + "\n", encoding="utf-8")
    out = f'  File "{tmp_path / "pkg" / "m.py"}", line 10, in f\npkg\\m.py:12: AssertionError\nother.py:3: x\n'
    snip = relevant_lines(tmp_path, out, ["pkg/m.py"], context=1)
    assert "pkg/m.py" in snip and "10| line10" in snip and "12| line12" in snip and "9| line9" in snip
    assert "other.py" not in snip
