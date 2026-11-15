from __future__ import annotations

import datetime
from dataclasses import dataclass, field
from typing import Iterable


class ValidationError(ValueError):
    """Raised when input validation fails."""


@dataclass
class Task:
    """A single task with metadata."""

    id: int
    title: str
    done: bool = False
    tags: list[str] = field(default_factory=list)
    due: datetime.date | None = None
    created_at: datetime.datetime | None = None

    def to_dict(self) -> dict:
        """Serialize the task to a dictionary."""
        d: dict = {
            "id": self.id,
            "title": self.title,
            "done": self.done,
            "tags": list(self.tags),
        }
        if self.due is not None:
            d["due"] = self.due.isoformat()
        if self.created_at is not None:
            d["created_at"] = self.created_at.isoformat()
        return d

    @classmethod
    def from_dict(cls, d: dict) -> Task:
        """Deserialize a task from a dictionary."""
        return cls(
            id=d["id"],
            title=d["title"],
            done=d["done"],
            tags=list(d["tags"]),
            due=datetime.date.fromisoformat(d["due"]) if d.get("due") else None,
            created_at=(
                datetime.datetime.fromisoformat(d["created_at"])
                if d.get("created_at")
                else None
            ),
        )


def validate_title(title: str) -> str:
    """Validate and normalize a task title.

    Strips surrounding whitespace. Raises ``ValidationError`` if the
    resulting title is empty or longer than 200 characters.
    """
    stripped = title.strip()
    if not stripped:
        raise ValidationError("Title cannot be empty")
    if len(stripped) > 200:
        raise ValidationError("Title exceeds 200 characters")
    return stripped


def normalize_tags(tags: Iterable[str]) -> list[str]:
    """Normalize a collection of tags.

    Lowercases, strips whitespace, drops empty strings, and
    deduplicates while preserving first-occurrence order.  Raises
    ``ValidationError`` if any (non-empty, stripped) tag contains
    whitespace.
    """
    seen: set[str] = set()
    result: list[str] = []
    for raw in tags:
        tag = raw.lower().strip()
        if not tag:
            continue
        if any(c.isspace() for c in tag):
            raise ValidationError(f"Tag contains whitespace: {tag!r}")
        if tag in seen:
            continue
        seen.add(tag)
        result.append(tag)
    return result
