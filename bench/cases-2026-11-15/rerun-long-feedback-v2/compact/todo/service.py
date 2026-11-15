from __future__ import annotations

import datetime
from typing import Callable, Iterable, Literal

from todo.models import Task, normalize_tags, validate_title
from todo.storage import TaskRepository


class TaskNotFound(Exception):
    """Raised when a requested task does not exist."""
    def __init__(self, task_id: int) -> None:
        self.task_id = task_id
        super().__init__(f"task {task_id} not found")


class TodoService:
    """Business logic layer for managing tasks."""

    def __init__(
        self,
        repo: TaskRepository,
        clock: Callable[[], datetime.datetime] = datetime.datetime.now,
    ) -> None:
        self.repo = repo
        self.clock = clock

    def add(
        self,
        title: str,
        tags: Iterable[str] = (),
        due: datetime.date | None = None,
    ) -> Task:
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
        self.repo.add(task)
        return task

    def complete(self, task_id: int) -> Task:
        task = self.repo.get(task_id)
        if task is None:
            raise TaskNotFound(task_id)
        task.done = True
        self.repo.update(task)
        return task

    def reopen(self, task_id: int) -> Task:
        task = self.repo.get(task_id)
        if task is None:
            raise TaskNotFound(task_id)
        task.done = False
        self.repo.update(task)
        return task

    def rename(self, task_id: int, title: str) -> Task:
        task = self.repo.get(task_id)
        if task is None:
            raise TaskNotFound(task_id)
        task.title = validate_title(title)
        self.repo.update(task)
        return task

    def delete(self, task_id: int) -> None:
        if not self.repo.delete(task_id):
            raise TaskNotFound(task_id)

    def list(
        self,
        status: Literal["all", "pending", "done"] = "pending",
        tag: str | None = None,
        overdue_only: bool = False,
    ) -> list[Task]:
        tasks = self.repo.list_all()
        now = self.clock()
        now_date = now.date()

        filtered = []
        for t in tasks:
            if status == "pending" and t.done:
                continue
            if status == "done" and not t.done:
                continue
            if tag and tag.lower() not in [tag.lower() for tag in t.tags]:
                continue
            if overdue_only and (t.done or t.due is None or t.due >= now_date):
                continue
            filtered.append(t)

        def sort_key(task: Task) -> tuple:
            if task.due is not None:
                return (0, task.due.isoformat(), task.id)
            return (1, "", task.id)

        return sorted(filtered, key=sort_key)
