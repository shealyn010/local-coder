from __future__ import annotations

import copy
import datetime
from typing import Callable, Iterable, Literal

from todo.models import Task, validate_title, normalize_tags, ValidationError
from todo.storage import TaskRepository, StorageError


class TaskNotFound(Exception):
    """Raised when a requested task is not found."""

    def __init__(self, task_id: int) -> None:
        self.task_id = task_id
        super().__init__(f"task {task_id} not found")


class TodoService:
    """Business logic layer for the todo application."""

    def __init__(self, repo: TaskRepository, clock: Callable[[], datetime.datetime] = datetime.datetime.now) -> None:
        self.repo = repo
        self.clock = clock

    def add(self, title: str, tags: Iterable[str] = (), due: datetime.date | None = None) -> Task:
        """Add a new task and return it."""
        validated_title = validate_title(title)
        normalized_tags = normalize_tags(tags)
        task_id = self.repo.next_id()
        task = Task(
            id=task_id,
            title=validated_title,
            tags=normalized_tags,
            due=due,
            created_at=self.clock(),
        )
        try:
            self.repo.add(task)
        except StorageError as e:
            raise RuntimeError(f"Failed to add task: {e}") from e
        return copy.deepcopy(task)

    def complete(self, task_id: int) -> Task:
        """Mark a task as completed."""
        task = self.repo.get(task_id)
        if task is None:
            raise TaskNotFound(task_id)
        task.done = True
        self.repo.update(task)
        return copy.deepcopy(task)

    def reopen(self, task_id: int) -> Task:
        """Mark a completed task as pending."""
        task = self.repo.get(task_id)
        if task is None:
            raise TaskNotFound(task_id)
        task.done = False
        self.repo.update(task)
        return copy.deepcopy(task)

    def rename(self, task_id: int, title: str) -> Task:
        """Rename a task."""
        task = self.repo.get(task_id)
        if task is None:
            raise TaskNotFound(task_id)
        task.title = validate_title(title)
        self.repo.update(task)
        return copy.deepcopy(task)

    def delete(self, task_id: int) -> None:
        """Delete a task."""
        if not self.repo.delete(task_id):
            raise TaskNotFound(task_id)

    def list(
        self,
        status: Literal["all", "pending", "done"] = "pending",
        tag: str | None = None,
        overdue_only: bool = False,
    ) -> list[Task]:
        """List tasks with optional filters and sorting."""
        tasks = self.repo.list_all()
        now = self.clock()
        now_date = now.date()

        filtered: list[Task] = []
        for t in tasks:
            if status == "pending" and t.done:
                continue
            if status == "done" and not t.done:
                continue
            if overdue_only and (t.done or t.due is None or t.due >= now_date):
                continue
            if tag is not None and tag.lower() not in t.tags:
                continue
            filtered.append(t)

        def sort_key(t: Task) -> tuple[int, int, int]:
            if t.due is not None:
                return (0, t.due.toordinal(), t.id)
            else:
                return (1, 0, t.id)

        filtered.sort(key=sort_key)
        return [copy.deepcopy(t) for t in filtered]
