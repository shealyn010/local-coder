from __future__ import annotations

import copy
import json
import os
import pathlib
from abc import ABC, abstractmethod
from typing import Iterable

from todo.models import Task


class StorageError(Exception):
    """Raised when a storage operation fails."""


class TaskRepository(ABC):
    """Abstract repository for persisting tasks."""

    @abstractmethod
    def add(self, task: Task) -> None:
        """Add a new task. Raises ``StorageError`` if the id already exists."""

    @abstractmethod
    def get(self, task_id: int) -> Task | None:
        """Return a copy of the task with the given id, or ``None``."""

    @abstractmethod
    def update(self, task: Task) -> None:
        """Update an existing task. Raises ``StorageError`` if the id is absent."""

    @abstractmethod
    def delete(self, task_id: int) -> bool:
        """Delete the task with the given id. Returns ``True`` if it existed."""

    @abstractmethod
    def list_all(self) -> list[Task]:
        """Return all tasks sorted by id."""

    @abstractmethod
    def next_id(self) -> int:
        """Return the next available id (1 + max id, or 1 if empty)."""


class InMemoryRepository(TaskRepository):
    """In-memory task repository with copy-on-read semantics."""

    def __init__(self) -> None:
        self._tasks: dict[int, Task] = {}

    def add(self, task: Task) -> None:
        if task.id in self._tasks:
            raise StorageError(f"Task with id {task.id} already exists")
        self._tasks[task.id] = copy.deepcopy(task)

    def get(self, task_id: int) -> Task | None:
        task = self._tasks.get(task_id)
        return copy.deepcopy(task) if task is not None else None

    def update(self, task: Task) -> None:
        if task.id not in self._tasks:
            raise StorageError(f"Task with id {task.id} not found")
        self._tasks[task.id] = copy.deepcopy(task)

    def delete(self, task_id: int) -> bool:
        if task_id in self._tasks:
            del self._tasks[task_id]
            return True
        return False

    def list_all(self) -> list[Task]:
        return [copy.deepcopy(self._tasks[tid]) for tid in sorted(self._tasks)]

    def next_id(self) -> int:
        if not self._tasks:
            return 1
        return max(self._tasks) + 1


class JsonFileRepository(TaskRepository):
    """JSON file-backed task repository with atomic writes."""

    def __init__(self, path: pathlib.Path) -> None:
        self._path = path
        self._tasks: dict[int, Task] = {}
        self._load()

    # -- internal helpers --------------------------------------------------

    def _load(self) -> None:
        if not self._path.exists():
            self._tasks = {}
            return
        try:
            text = self._path.read_text(encoding="utf-8")
            data = json.loads(text)
            for td in data["tasks"]:
                t = Task.from_dict(td)
                self._tasks[t.id] = t
        except (json.JSONDecodeError, KeyError, TypeError, ValueError):
            raise StorageError(f"Could not parse {self._path}")

    def _save(self) -> None:
        tmp = self._path.with_suffix(".tmp")
        data = {"tasks": [t.to_dict() for t in self._tasks.values()]}
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self._path)

    # -- public API --------------------------------------------------------

    def add(self, task: Task) -> None:
        if task.id in self._tasks:
            raise StorageError(f"Task with id {task.id} already exists")
        self._tasks[task.id] = copy.deepcopy(task)
        self._save()

    def get(self, task_id: int) -> Task | None:
        task = self._tasks.get(task_id)
        return copy.deepcopy(task) if task is not None else None

    def update(self, task: Task) -> None:
        if task.id not in self._tasks:
            raise StorageError(f"Task with id {task.id} not found")
        self._tasks[task.id] = copy.deepcopy(task)
        self._save()

    def delete(self, task_id: int) -> bool:
        if task_id in self._tasks:
            del self._tasks[task_id]
            self._save()
            return True
        return False

    def list_all(self) -> list[Task]:
        return [copy.deepcopy(self._tasks[tid]) for tid in sorted(self._tasks)]

    def next_id(self) -> int:
        if not self._tasks:
            return 1
        return max(self._tasks) + 1
