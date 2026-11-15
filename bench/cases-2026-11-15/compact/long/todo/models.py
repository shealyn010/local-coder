from __future__ import annotations

import datetime
from dataclasses import dataclass, field
from typing import Iterable


class ValidationError(ValueError):
    """Raised when input fails validation."""
    pass


@dataclass
class Task:
    """Represents a single todo task."""
    id: int
    title: str
    done: bool = False
    tags: list[str] = field(default_factory=list)
    due: datetime.date | None = None
    created_at: datetime.datetime | None = None

    def to_dict(self) -> dict:
        """Serialize the task to a dictionary for storage."""
        return {
            "id": self.id,
            "title": self.title,
            "done": self.done,
            "tags": list(self.tags),
            "due": self.due.isoformat() if self.due else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }

    @classmethod
    def from_dict(cls, d: dict) -> Task:
        """Reconstruct a task from a dictionary."""
        due = datetime.date.fromisoformat(d["due"]) if d.get("due") else None
        created_at = datetime.datetime.fromisoformat(d["created_at"]) if d.get("created_at") else None
        return cls(
            id=d["id"],
            title=d["title"],
            done=d["done"],
            tags=list(d["tags"]),
            due=due,
            created_at=created_at,
        )


def validate_title(title: str) -> str:
    """Strip whitespace and validate title length."""
    stripped = title.strip()
    if not stripped or len(stripped) > 200:
        raise ValidationError("Title must be non-empty and at most 200 characters.")
    return stripped


def normalize_tags(tags: Iterable[str]) -> list[str]:
    """Lowercase, strip, deduplicate tags and validate whitespace."""
    result: list[str] = []
    seen: set[str] = set()
    for raw in tags:
        tag = raw.strip().lower()
        if not tag:
            continue
        if any(c.isspace() for c in tag):
            raise ValidationError("Tag must not contain whitespace.")
        if tag not in seen:
            seen.add(tag)
            result.append(tag)
    return result
