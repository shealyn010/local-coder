"""Three modification tasks on the todo app: spec, files to change, visible test, hidden test."""

HEADER = '''import datetime as dt
import io
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from todo.cli import main  # noqa: E402
from todo.models import Task, ValidationError  # noqa: E402
from todo.service import TaskNotFound, TodoService  # noqa: E402
from todo.storage import InMemoryRepository, JsonFileRepository  # noqa: E402

NOW = dt.datetime(2026, 11, 15, 9, 0, 0)


def svc(repo=None):
    return TodoService(repo or InMemoryRepository(), clock=lambda: NOW)


def run(s, *argv):
    out, err = io.StringIO(), io.StringIO()
    return main(list(argv), s, out, err), out.getvalue(), err.getvalue()
'''

TASKS = {
    "t1_service": {
        "files": ["todo/service.py"],
        "spec": """Add two public methods to `TodoService` in todo/service.py. Do not change any other file or existing method.

1. `set_tags(self, task_id: int, tags: Iterable[str]) -> Task`
   - Replaces the task's tags with the given tags, normalized exactly like `add` normalizes tags
     (reuse the existing tag normalization function from todo/models.py; tags containing whitespace raise ValidationError).
   - Persists the change through the repository, like `rename` does.
   - Missing task id -> raise TaskNotFound(task_id).
   - Returns the updated Task. All other task fields stay unchanged.

2. `stats(self) -> dict[str, int]`
   - Returns {"total": ..., "done": ..., "pending": ..., "overdue": ...} over all tasks in the repository.
   - "overdue" counts tasks that are not done and whose due date is before the clock's current date
     (same definition as `list(overdue_only=True)`).""",
        "visible": HEADER + '''

def test_set_tags_normalizes():
    s = svc()
    t = s.add("a", tags=["x"])
    assert s.set_tags(t.id, [" Home", "home", "Shop"]).tags == ["home", "shop"]


def test_set_tags_missing():
    with pytest.raises(TaskNotFound):
        svc().set_tags(9, ["a"])


def test_stats_basic():
    s = svc()
    a = s.add("a")
    s.add("b")
    s.complete(a.id)
    assert s.stats() == {"total": 2, "done": 1, "pending": 1, "overdue": 0}
''',
        "hidden": HEADER + '''

def test_set_tags_persists_json(tmp_path):
    p = tmp_path / "t.json"
    s = svc(JsonFileRepository(p))
    t = s.add("a", due=dt.date(2026, 12, 1))
    s.set_tags(t.id, ["Work"])
    again = svc(JsonFileRepository(p)).list("all")[0]
    assert again.tags == ["work"] and again.title == "a" and again.due == dt.date(2026, 12, 1)


def test_set_tags_whitespace_rejected():
    s = svc()
    t = s.add("a")
    with pytest.raises(ValidationError):
        s.set_tags(t.id, ["two words"])


def test_set_tags_empty_clears():
    s = svc()
    t = s.add("a", tags=["x"])
    assert s.set_tags(t.id, []).tags == []


def test_stats_overdue_excludes_done_and_today():
    s = svc()
    s.add("late", due=dt.date(2026, 11, 14))
    s.add("today", due=dt.date(2026, 11, 15))
    d = s.add("late-done", due=dt.date(2026, 11, 1))
    s.complete(d.id)
    assert s.stats() == {"total": 3, "done": 1, "pending": 2, "overdue": 1}
''',
    },
    "t2_cli": {
        "files": ["todo/cli.py"],
        "spec": """Add two sub-commands to `main` in todo/cli.py. Do not change any other file; keep all existing commands working.

1. `rename ID TITLE` -> calls the service's existing rename method; prints `renamed N` (N = id) and returns 0.
2. `show ID` -> prints exactly one line for that task, in exactly the same format that `list` uses for a task line
   (status box, id, title, `#tags`, optional ` (due YYYY-MM-DD)`), and returns 0.
   Use only existing TodoService methods to find the task (there is no get method on the service).
Errors: a missing task prints `error: task N not found` to `err` and returns 1; an invalid title (ValidationError)
prints `error: <message>` to `err` and returns 1 — the same way existing commands report errors.""",
        "visible": HEADER + '''

def test_rename_and_show():
    s = svc()
    run(s, "add", "Buy milk", "--tag", "home")
    assert run(s, "rename", "1", "Buy oat milk") == (0, "renamed 1\\n", "")
    assert run(s, "show", "1") == (0, "[ ] 1 Buy oat milk #home\\n", "")


def test_show_missing():
    code, out, err = run(svc(), "show", "9")
    assert code == 1 and err == "error: task 9 not found\\n"
''',
        "hidden": HEADER + '''

def test_show_done_with_due_matches_list():
    s = svc()
    run(s, "add", "Pay", "--tag", "Bills", "--due", "2026-11-20")
    run(s, "done", "1")
    line = run(s, "list", "--all")[1]
    assert run(s, "show", "1") == (0, line, "")


def test_rename_validation_error():
    s = svc()
    run(s, "add", "a")
    code, out, err = run(s, "rename", "1", "   ")
    assert code == 1 and err.startswith("error: ") and out == ""


def test_rename_missing():
    assert run(svc(), "rename", "4", "x") == (1, "", "error: task 4 not found\\n")


def test_existing_commands_still_work():
    s = svc()
    assert run(s, "add", "x")[0] == 0 and run(s, "list")[1] == "[ ] 1 x\\n" and run(s, "bogus")[0] == 2
''',
    },
    "t3_models": {
        "files": ["todo/models.py"],
        "spec": """Add task priority to todo/models.py. Do not change any other file.

1. Add a field `priority: int = 0` to the `Task` dataclass. Existing code constructs Task both with keywords and with
   positional arguments in the current field order, so existing positional calls must keep working.
2. Add `validate_priority(priority: int) -> int`: returns the value if it is an int in 0..3 (inclusive); otherwise raise
   ValidationError. `bool` values are not valid priorities.
3. `Task.to_dict()` must include "priority"; `Task.from_dict()` must restore it, and must still accept dictionaries saved
   by older versions that have no "priority" key (default 0). Round trips must stay exact.""",
        "visible": HEADER + '''

from todo.models import validate_priority  # noqa: E402


def test_default_and_roundtrip():
    t = Task(1, "x")
    assert t.priority == 0
    t2 = Task(2, "y", priority=3)
    assert Task.from_dict(t2.to_dict()) == t2 and t2.to_dict()["priority"] == 3


@pytest.mark.parametrize("bad", [-1, 4, "2", 1.5, True])
def test_validate_priority_rejects(bad):
    with pytest.raises(ValidationError):
        validate_priority(bad)


def test_validate_priority_ok():
    assert validate_priority(2) == 2
''',
        "hidden": HEADER + '''

def test_old_record_without_priority():
    old = {"id": 1, "title": "x", "done": False, "tags": [], "due": None, "created_at": None}
    old = {k: v for k, v in old.items() if v is not None}
    assert Task.from_dict(old).priority == 0


def test_positional_construction_unchanged():
    t = Task(3, "x", True, ["a"], dt.date(2026, 1, 2), NOW)
    assert t.done is True and t.tags == ["a"] and t.due == dt.date(2026, 1, 2) and t.created_at == NOW and t.priority == 0


def test_json_repo_persists_priority(tmp_path):
    repo = JsonFileRepository(tmp_path / "t.json")
    repo.add(Task(1, "x", priority=2))
    assert JsonFileRepository(tmp_path / "t.json").get(1).priority == 2


def test_service_add_still_defaults_priority():
    assert svc().add("a").priority == 0
''',
    },
}
