from __future__ import annotations

import datetime
from dataclasses import dataclass, field
from typing import Iterable


class ValidationError(ValueError):
    """Raised when input validation fails."""


@dataclass
class Task:
    """Represents a todo task."""

    id: int
    title: str
    done: bool = False
    tags: list[str] = field(default_factory=list)
    due: datetime.date | None = None
    created_at: datetime.datetime | None = None

    def to_dict(self) -> dict:
        """Convert task to a dictionary for serialization."""
        d: dict = {
            "id": self.id,
            "title": self.title,
            "done": self.done,
            "tags": self.tags,
        }
        if self.due is not None:
            d["due"] = self.due.isoformat()
        if self.created_at is not None:
            d["created_at"] = self.created_at.isoformat()
        return d

    @classmethod
    def from_dict(cls, d: dict) -> Task:
        """Create a Task from a dictionary."""
        due = datetime.date.fromisoformat(d["due"]) if "due" in d else None
        created_at = datetime.datetime.fromisoformat(d["created_at"]) if "created_at" in d else None
        return cls(
            id=d["id"],
            title=d["title"],
            done=d["done"],
            tags=list(d.get("tags", [])),
            due=due,
            created_at=created_at,
        )


def validate_title(title: str) -> str:
    """Validate and strip a task title."""
    stripped = title.strip()
    if not stripped or len(stripped) > 200:
        raise ValidationError("Title must be between 1 and 200 characters.")
    return stripped


def normalize_tags(tags: Iterable[str]) -> list[str]:
    """Normalize a list of tags: lowercase, strip, deduplicate, validate."""
    seen: set[str] = set()
    result: list[str] = []
    for tag in tags:
        t = tag.strip().lower()
        if not t:
            continue
        if any(c.isspace() for c in t):
            raise ValidationError("Tag must not contain whitespace.")
        if t not in seen:
            seen.add(t)
            result.append(t)
    return result
