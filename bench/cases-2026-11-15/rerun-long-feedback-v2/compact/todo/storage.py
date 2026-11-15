from __future__ import annotations

import json
import os
import pathlib
from abc import ABC, abstractmethod
from copy import deepcopy
from typing import TYPE_CHECKING

from todo.models import Task


class StorageError(Exception):
    """Raised when storage operations fail."""
    pass


class TaskRepository(ABC):
    """Abstract base class for task storage repositories."""

    @abstractmethod
    def add(self, task: Task) -> None: ...

    @abstractmethod
    def get(self, task_id: int) -> Task | None: ...

    @abstractmethod
    def update(self, task: Task) -> None: ...

    @abstractmethod
    def delete(self, task_id: int) -> bool: ...

    @abstractmethod
    def list_all(self) -> list[Task]: ...

    @abstractmethod
    def next_id(self) -> int: ...


class InMemoryRepository(TaskRepository):
    """In-memory task repository implementation."""

    def __init__(self) -> None:
        self._store: dict[int, Task] = {}

    def add(self, task: Task) -> None:
        if task.id in self._store:
            raise StorageError(f"Task {task.id} already exists.")
        self._store[task.id] = task

    def get(self, task_id: int) -> Task | None:
        task = self._store.get(task_id)
        return deepcopy(task) if task else None

    def update(self, task: Task) -> None:
        if task.id not in self._store:
            raise StorageError(f"Task {task.id} not found.")
        self._store[task.id] = task

    def delete(self, task_id: int) -> bool:
        if task_id in self._store:
            del self._store[task_id]
            return True
        return False

    def list_all(self) -> list[Task]:
        return [deepcopy(t) for t in sorted(self._store.values(), key=lambda t: t.id)]

    def next_id(self) -> int:
        if not self._store:
            return 1
        return max(self._store.keys()) + 1


class JsonFileRepository(TaskRepository):
    """JSON file-backed task repository with atomic writes."""

    def __init__(self, path: pathlib.Path) -> None:
        self._path = path

    def _load(self) -> dict:
        if not self._path.exists():
            return {"tasks": []}
        try:
            text = self._path.read_text(encoding="utf-8")
            data = json.loads(text)
            if not isinstance(data, dict) or "tasks" not in data:
                raise StorageError("Invalid JSON structure.")
            return data
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise StorageError("Unparseable file.")

    def _save(self, data: dict) -> None:
        dir_path = self._path.parent
        tmp_path = dir_path / f".tmp_{self._path.name}"
        try:
            tmp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp_path, self._path)
        except Exception:
            if tmp_path.exists():
                tmp_path.unlink()
            raise

    def add(self, task: Task) -> None:
        data = self._load()
        if any(t["id"] == task.id for t in data["tasks"]):
            raise StorageError(f"Task {task.id} already exists.")
        data["tasks"].append(task.to_dict())
        self._save(data)

    def get(self, task_id: int) -> Task | None:
        data = self._load()
        for t in data["tasks"]:
            if t["id"] == task_id:
                return Task.from_dict(t)
        return None

    def update(self, task: Task) -> None:
        data = self._load()
        for i, t in enumerate(data["tasks"]):
            if t["id"] == task.id:
                data["tasks"][i] = task.to_dict()
                self._save(data)
                return
        raise StorageError(f"Task {task.id} not found.")

    def delete(self, task_id: int) -> bool:
        data = self._load()
        new_tasks = [t for t in data["tasks"] if t["id"] != task_id]
        if len(new_tasks) == len(data["tasks"]):
            return False
        data["tasks"] = new_tasks
        self._save(data)
        return True

    def list_all(self) -> list[Task]:
        data = self._load()
        return [Task.from_dict(t) for t in sorted(data["tasks"], key=lambda t: t["id"])]

    def next_id(self) -> int:
        data = self._load()
        if not data["tasks"]:
            return 1
        return max(t["id"] for t in data["tasks"]) + 1
