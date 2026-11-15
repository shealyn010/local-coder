from __future__ import annotations

import abc
import copy
import json
import os
import pathlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from todo.models import Task


class StorageError(Exception):
    """Raised when a storage operation fails."""


class TaskRepository(abc.ABC):
    """Abstract base class for task repositories."""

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
    """In-memory implementation of TaskRepository."""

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
    """JSON file persistence implementation of TaskRepository."""

    def __init__(self, path: pathlib.Path) -> None:
        self._path = path

    def _load(self) -> dict[str, list[dict]]:
        if not self._path.exists():
            return {"tasks": []}
        try:
            text = self._path.read_text(encoding="utf-8")
            data = json.loads(text)
            if "tasks" not in data:
                raise StorageError("Invalid JSON structure.")
            return data
        except json.JSONDecodeError as e:
            raise StorageError(f"Unparseable file: {e}") from e

    def _save(self, data: dict[str, list[dict]]) -> None:
        tmp_path = self._path.with_suffix(".tmp")
        text = json.dumps(data, ensure_ascii=False, indent=2)
        tmp_path.write_text(text, encoding="utf-8")
        os.replace(tmp_path, self._path)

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
        for i, t_dict in enumerate(data["tasks"]):
            if t_dict["id"] == task.id:
                data["tasks"][i] = task.to_dict()
                self._save(data)
                return
        raise StorageError(f"Task with id {task.id} not found.")

    def delete(self, task_id: int) -> bool:
        data = self._load()
        initial_len = len(data["tasks"])
        data["tasks"] = [t for t in data["tasks"] if t["id"] != task_id]
        if len(data["tasks"]) < initial_len:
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
