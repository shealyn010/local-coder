from __future__ import annotations

import abc
import copy
import json
import os
import pathlib
import tempfile
from typing import TYPE_CHECKING

from todo.models import Task


class StorageError(Exception):
    """Raised on storage failures."""
    pass


class TaskRepository(abc.ABC):
    """Abstract base class for task storage backends."""

    @abc.abstractmethod
    def add(self, task: Task) -> None: ...

    @abc.abstractmethod
    def get(self, task_id: int) -> Task | None: ...

    @abc.abstractmethod
    def update(self, task: Task) -> None: ...

    @abc.abstractmethod
    def delete(self, task_id: int) -> bool: ...

    @abc.abstractmethod
    def list_all(self) -> list[Task]: ...

    @abc.abstractmethod
    def next_id(self) -> int: ...


class InMemoryRepository(TaskRepository):
    """In-memory task storage with deep-copy isolation."""

    def __init__(self) -> None:
        self._tasks: dict[int, Task] = {}

    def add(self, task: Task) -> None:
        if task.id in self._tasks:
            raise StorageError(f"Task with id {task.id} already exists.")
        self._tasks[task.id] = task

    def get(self, task_id: int) -> Task | None:
        task = self._tasks.get(task_id)
        return copy.deepcopy(task) if task else None

    def update(self, task: Task) -> None:
        if task.id not in self._tasks:
            raise StorageError(f"Task with id {task.id} not found.")
        self._tasks[task.id] = task

    def delete(self, task_id: int) -> bool:
        if task_id in self._tasks:
            del self._tasks[task_id]
            return True
        return False

    def list_all(self) -> list[Task]:
        return [copy.deepcopy(t) for t in sorted(self._tasks.values(), key=lambda t: t.id)]

    def next_id(self) -> int:
        if not self._tasks:
            return 1
        return max(self._tasks.keys()) + 1


class JsonFileRepository(TaskRepository):
    """JSON file-backed task storage with atomic writes."""

    def __init__(self, path: pathlib.Path) -> None:
        self.path = path

    def _load(self) -> dict:
        if not self.path.exists():
            return {"tasks": []}
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict) or "tasks" not in data or not isinstance(data["tasks"], list):
                raise StorageError("Invalid JSON structure.")
            return data
        except (json.JSONDecodeError, ValueError):
            raise StorageError("Unparseable JSON file.")

    def _save(self, data: dict) -> None:
        dir_path = self.path.parent
        fd, tmp_path = tempfile.mkstemp(dir=dir_path, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            os.replace(tmp_path, self.path)
        except Exception:
            os.unlink(tmp_path)
            raise

    def add(self, task: Task) -> None:
        data = self._load()
        if any(t["id"] == task.id for t in data["tasks"]):
            raise StorageError(f"Task with id {task.id} already exists.")
        data["tasks"].append(task.to_dict())
        self._save(data)

    def get(self, task_id: int) -> Task | None:
        data = self._load()
        for t_dict in data["tasks"]:
            if t_dict["id"] == task_id:
                return Task.from_dict(t_dict)
        return None

    def update(self, task: Task) -> None:
        data = self._load()
        found = False
        for i, t_dict in enumerate(data["tasks"]):
            if t_dict["id"] == task.id:
                data["tasks"][i] = task.to_dict()
                found = True
                break
        if not found:
            raise StorageError(f"Task with id {task.id} not found.")
        self._save(data)

    def delete(self, task_id: int) -> bool:
        data = self._load()
        for i, t_dict in enumerate(data["tasks"]):
            if t_dict["id"] == task_id:
                data["tasks"].pop(i)
                self._save(data)
                return True
        return False

    def list_all(self) -> list[Task]:
        data = self._load()
        return [Task.from_dict(t) for t in sorted(data["tasks"], key=lambda t: t["id"])]

    def next_id(self) -> int:
        data = self._load()
        if not data["tasks"]:
            return 1
        return max(t["id"] for t in data["tasks"]) + 1
