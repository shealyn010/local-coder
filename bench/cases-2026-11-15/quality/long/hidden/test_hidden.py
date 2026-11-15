import ast
import datetime as dt
import io
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from todo.cli import main  # noqa: E402
from todo.models import Task, ValidationError  # noqa: E402
from todo.service import TaskNotFound, TodoService  # noqa: E402
from todo.storage import InMemoryRepository, JsonFileRepository, StorageError, TaskRepository  # noqa: E402

NOW = dt.datetime(2026, 11, 15, 9, 0, 0)


def svc(repo=None):
    return TodoService(repo or InMemoryRepository(), clock=lambda: NOW)


@pytest.mark.parametrize("repo_factory", ["mem", "json"])
def test_returned_tasks_are_copies(tmp_path, repo_factory):
    repo = InMemoryRepository() if repo_factory == "mem" else JsonFileRepository(tmp_path / "t.json")
    repo.add(Task(1, "orig", tags=["a"]))
    t = repo.get(1)
    t.title = "hacked"
    t.tags.append("b")
    assert repo.get(1).title == "orig" and repo.get(1).tags == ["a"]


def test_repo_contract(tmp_path):
    for repo in (InMemoryRepository(), JsonFileRepository(tmp_path / "x.json")):
        assert isinstance(repo, TaskRepository) and repo.next_id() == 1 and repo.list_all() == []
        repo.add(Task(5, "a"))
        with pytest.raises(StorageError):
            repo.add(Task(5, "dup"))
        with pytest.raises(StorageError):
            repo.update(Task(7, "missing"))
        assert repo.next_id() == 6 and repo.delete(5) is True and repo.delete(5) is False


def test_atomic_write_leaves_no_temp_files(tmp_path):
    repo = JsonFileRepository(tmp_path / "t.json")
    for i in range(1, 4):
        repo.add(Task(i, f"t{i}"))
    assert sorted(p.name for p in tmp_path.iterdir()) == ["t.json"]


def test_task_not_found_attr():
    with pytest.raises(TaskNotFound) as ei:
        svc().rename(42, "x")
    assert ei.value.task_id == 42


def test_reopen_rename_delete():
    s = svc()
    t = s.add("a")
    s.complete(t.id)
    assert s.reopen(t.id).done is False
    assert s.rename(t.id, "  b  ").title == "b"
    with pytest.raises(ValidationError):
        s.rename(t.id, "")
    s.delete(t.id)
    with pytest.raises(TaskNotFound):
        s.delete(t.id)


def test_done_task_not_overdue_and_created_at():
    s = svc()
    t = s.add("x", due=dt.date(2026, 1, 1))
    assert t.created_at == NOW
    s.complete(t.id)
    assert s.list("all", overdue_only=True) == []


def test_cli_validation_error_and_rm_reopen():
    s = svc()
    code, _, err = run(s, "add", "   ")
    assert code == 1 and err.startswith("error: ")
    run(s, "add", "a")
    assert run(s, "done", "1")[1] == "completed 1\n"
    assert run(s, "reopen", "1")[1] == "reopened 1\n"
    assert run(s, "rm", "1")[1] == "removed 1\n"


def test_cli_list_done_and_overdue():
    s = svc()
    run(s, "add", "late", "--due", "2026-11-01")
    run(s, "add", "fine")
    assert run(s, "list", "--overdue")[1] == "[ ] 1 late (due 2026-11-01)\n"
    assert run(s, "list", "--done")[1] == "no tasks\n"


def run(s, *argv):
    out, err = io.StringIO(), io.StringIO()
    return main(list(argv), s, out, err), out.getvalue(), err.getvalue()


def test_layering():
    """models imports nothing from todo; storage only models; service no cli; nobody imports cli."""
    def todo_imports(name):
        tree = ast.parse((ROOT / "todo" / f"{name}.py").read_text(encoding="utf-8"))
        mods = set()
        for n in ast.walk(tree):
            if isinstance(n, ast.ImportFrom) and n.module:
                mods.add(("." * n.level) + n.module)
            elif isinstance(n, ast.Import):
                mods.update(a.name for a in n.names)
        return {m.split(".")[-1] for m in mods if m.startswith(".") or m.startswith("todo")}
    assert todo_imports("models") <= set()
    assert todo_imports("storage") <= {"models"}
    assert todo_imports("service") <= {"models", "storage"}
