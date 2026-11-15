from __future__ import annotations

import datetime as dt
from typing import Callable, Literal

from todo.models import Task, normalize_tags, validate_title
from todo.storage import TaskRepository


class TaskNotFound(Exception):
    """Raised when a task with the given id does not exist."""

    def __init__(self, task_id: int) -> None:
        self.task_id = task_id
        super().__init__(f"task {task_id} not found")


class TodoService:
    """Business logic layer for managing tasks."""

    def __init__(
        self,
        repo: TaskRepository,
        clock: Callable[[], dt.datetime] = dt.datetime.now,
    ) -> None:
        self._repo = repo
        self._clock = clock

    def add(
        self,
        title: str,
        tags: Iterable[str] = (),
        due: dt.date | None = None,
    ) -> Task:
        """Create and persist a new task."""
        validated_title = validate_title(title)
        normalized_tags = normalize_tags(tags)
        task_id = self._repo.next_id()
        task = Task(
            id=task_id,
            title=validated_title,
            tags=normalized_tags,
            due=due,
            created_at=self._clock(),
        )
        self._repo.add(task)
        return task

    def complete(self, task_id: int) -> Task:
        """Mark a task as completed."""
        task = self._repo.get(task_id)
        if task is None:
            raise TaskNotFound(task_id)
        task.done = True
        self._repo.update(task)
        return task

    def reopen(self, task_id: int) -> Task:
        """Mark a completed task as pending."""
        task = self._repo.get(task_id)
        if task is None:
            raise TaskNotFound(task_id)
        task.done = False
        self._repo.update(task)
        return task

    def rename(self, task_id: int, title: str) -> Task:
        """Rename a task after validating the new title."""
        task = self._repo.get(task_id)
        if task is None:
            raise TaskNotFound(task_id)
        task.title = validate_title(title)
        self._repo.update(task)
        return task

    def delete(self, task_id: int) -> None:
        """Delete a task. Raises ``TaskNotFound`` if absent."""
        if not self._repo.delete(task_id):
            raise TaskNotFound(task_id)

    def list(
        self,
        status: Literal["all", "pending", "done"] = "pending",
        tag: str | None = None,
        overdue_only: bool = False,
    ) -> list[Task]:
        """Return filtered and sorted tasks.

        *status* controls which tasks are included.
        *tag* filters case-insensitively.
        *overdue_only* keeps only incomplete tasks whose due date is
        strictly before the current date.

        Tasks with a due date are sorted by ``(due, id)`` first;
        tasks without a due date follow, sorted by ``id``.
        """
        now = self._clock()
        now_date = now.date()

        filtered: list[Task] = []
        for task in self._repo.list_all():
            if status == "pending" and task.done:
                continue
            if status == "done" and not task.done:
                continue
            if tag is not None and tag.lower() not in task.tags:
                continue
            if overdue_only and (task.done or task.due is None or task.due >= now_date):
                continue
            filtered.append(task)

        def _sort_key(t: Task) -> tuple[int, dt.date | None, int]:
            if t.due is not None:
                return (0, t.due, t.id)
            return (1, None, t.id)

        return sorted(filtered, key=_sort_key)
