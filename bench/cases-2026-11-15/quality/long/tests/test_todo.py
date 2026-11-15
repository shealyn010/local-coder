import datetime as dt
import io
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from todo.cli import main  # noqa: E402
from todo.models import Task, ValidationError, normalize_tags, validate_title  # noqa: E402
from todo.service import TaskNotFound, TodoService  # noqa: E402
from todo.storage import InMemoryRepository, JsonFileRepository, StorageError  # noqa: E402

NOW = dt.datetime(2026, 11, 15, 9, 0, 0)


def svc(repo=None):
    return TodoService(repo or InMemoryRepository(), clock=lambda: NOW)


def test_validate_title():
    assert validate_title("  hi ") == "hi"
    for bad in ["", "   ", "x" * 201]:
        with pytest.raises(ValidationError):
            validate_title(bad)


def test_normalize_tags():
    assert normalize_tags(["Home", " shop", "home", ""]) == ["home", "shop"]
    with pytest.raises(ValidationError):
        normalize_tags(["two words"])


def test_task_roundtrip():
    t = Task(3, "x", True, ["a"], dt.date(2026, 1, 2), NOW)
    assert Task.from_dict(t.to_dict()) == t


def test_add_and_list_order():
    s = svc()
    s.add("no due")
    s.add("later", due=dt.date(2026, 12, 1))
    s.add("sooner", due=dt.date(2026, 11, 20))
    assert [t.title for t in s.list()] == ["sooner", "later", "no due"]


def test_complete_and_filters():
    s = svc()
    a = s.add("a", tags=["Work"])
    s.add("b")
    s.complete(a.id)
    assert [t.title for t in s.list("done")] == ["a"]
    assert [t.title for t in s.list("pending")] == ["b"]
    assert [t.title for t in s.list("all", tag="WORK")] == ["a"]


def test_overdue():
    s = svc()
    s.add("late", due=dt.date(2026, 11, 14))
    s.add("today", due=dt.date(2026, 11, 15))
    assert [t.title for t in s.list(overdue_only=True)] == ["late"]


def test_not_found():
    with pytest.raises(TaskNotFound, match="task 9 not found"):
        svc().complete(9)


def test_json_repo_persists(tmp_path):
    p = tmp_path / "tasks.json"
    s = svc(JsonFileRepository(p))
    s.add("persist me", tags=["x"], due=dt.date(2026, 11, 30))
    again = svc(JsonFileRepository(p))
    assert again.list()[0].title == "persist me"
    assert "tasks" in json.loads(p.read_text(encoding="utf-8"))


def test_json_repo_corrupt(tmp_path):
    p = tmp_path / "tasks.json"
    p.write_text("{not json", encoding="utf-8")
    with pytest.raises(StorageError):
        JsonFileRepository(p).list_all()


def run(s, *argv):
    out, err = io.StringIO(), io.StringIO()
    code = main(list(argv), s, out, err)
    return code, out.getvalue(), err.getvalue()


def test_cli_flow():
    s = svc()
    assert run(s, "add", "Buy milk", "--tag", "Home", "--tag", "shop", "--due", "2026-11-20") == (0, "added 1\n", "")
    assert run(s, "add", "Call mom")[1] == "added 2\n"
    assert run(s, "done", "1")[1] == "completed 1\n"
    code, out, _ = run(s, "list", "--all")
    assert out == "[x] 1 Buy milk #home #shop (due 2026-11-20)\n[ ] 2 Call mom\n"


def test_cli_errors():
    s = svc()
    code, out, err = run(s, "done", "5")
    assert code == 1 and err == "error: task 5 not found\n"
    assert run(s, "add", "x", "--due", "2026-13-01")[0] == 1
    assert run(s, "list")[1] == "no tasks\n"
    assert run(s, "bogus")[0] == 2
