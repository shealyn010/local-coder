from __future__ import annotations

import datetime
from dataclasses import dataclass, field
from typing import Iterable


class ValidationError(ValueError):
    """Raised when input validation fails."""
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
        """Convert task to a serializable dictionary."""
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
        """Create a Task instance from a dictionary."""
        return cls(
            id=d["id"],
            title=d["title"],
            done=d["done"],
            tags=list(d.get("tags", [])),
            due=datetime.date.fromisoformat(d["due"]) if d.get("due") else None,
            created_at=datetime.datetime.fromisoformat(d["created_at"]) if d.get("created_at") else None,
        )


def validate_title(title: str) -> str:
    """Validate and strip a task title. Raises ValidationError on invalid input."""
    stripped = title.strip()
    if not stripped or len(stripped) > 200:
        raise ValidationError("Title must be between 1 and 200 characters.")
    return stripped


def normalize_tags(tags: Iterable[str]) -> list[str]:
    """Normalize a collection of tags. Raises ValidationError on invalid tags."""
    seen: set[str] = set()
    result: list[str] = []
    for tag in tags:
        t = tag.strip().lower()
        if not t:
            continue
        if " " in t:
            raise ValidationError(f"Tag '{t}' contains whitespace.")
        if t not in seen:
            seen.add(t)
            result.append(t)
    return result
