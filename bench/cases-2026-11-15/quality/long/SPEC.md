# Todo package (todo/)

A small layered todo application. Standard library only, Python 3.13, type hints everywhere.
Layers depend only downward: cli → service → storage → models. `todo/__init__.py` already exists (empty).

## todo/models.py
- `class ValidationError(ValueError)`
- `@dataclass class Task`: `id: int`, `title: str`, `done: bool = False`, `tags: list[str] = []` (use a default factory),
  `due: datetime.date | None = None`, `created_at: datetime.datetime | None = None`
- `validate_title(title: str) -> str`: strip whitespace; empty or longer than 200 characters → `ValidationError`; returns the stripped title.
- `normalize_tags(tags: Iterable[str]) -> list[str]`: lowercase, strip, drop empty, de-duplicate keeping first occurrence order;
  a tag containing whitespace → `ValidationError`.
- `Task.to_dict() -> dict` and `Task.from_dict(d) -> Task` (classmethod); dates as ISO strings (`due` "YYYY-MM-DD", `created_at` full ISO); round-trip exact.

## todo/storage.py
- `class StorageError(Exception)`
- `class TaskRepository(ABC)`: abstract `add(task) -> None`, `get(task_id) -> Task | None`, `update(task) -> None`,
  `delete(task_id) -> bool` (False if absent), `list_all() -> list[Task]` (sorted by id), `next_id() -> int` (1 + max id, or 1 if empty).
- `InMemoryRepository(TaskRepository)`; `add` with an existing id → `StorageError`; `update` of a missing id → `StorageError`.
  Returned tasks must be copies: mutating a returned Task must not change stored state.
- `JsonFileRepository(TaskRepository)(path: pathlib.Path)`: same semantics as InMemoryRepository, persisted as a JSON object
  `{"tasks": [ ...task dicts... ]}` in UTF-8. Missing file = empty. Unparseable file → `StorageError`.
  Every write is atomic: write to a temporary file in the same directory, then `os.replace`.

## todo/service.py
- `class TaskNotFound(Exception)` with attribute `task_id` and message `"task {id} not found"`.
- `class TodoService(repo: TaskRepository, clock: Callable[[], datetime.datetime] = datetime.datetime.now)`
  - `add(title: str, tags: Iterable[str] = (), due: date | None = None) -> Task` (validates title, normalizes tags, id from `repo.next_id()`, `created_at=clock()`)
  - `complete(task_id) -> Task`, `reopen(task_id) -> Task`, `rename(task_id, title) -> Task`, `delete(task_id) -> None` — missing id → `TaskNotFound`
  - `list(status: Literal["all", "pending", "done"] = "pending", tag: str | None = None, overdue_only: bool = False) -> list[Task]`
    - `tag` matches case-insensitively; overdue = not done and `due < clock().date()`
    - order: tasks with a due date first by (due, id); then tasks without due date by id

## todo/cli.py
`main(argv: list[str], service: TodoService, out: TextIO = sys.stdout, err: TextIO = sys.stderr) -> int` using `argparse`:
- `add TITLE [--tag T]... [--due YYYY-MM-DD]` → prints `added N`; bad date → error
- `done ID` → `completed N`; `reopen ID` → `reopened N`; `rm ID` → `removed N`
- `list [--all | --done] [--tag T] [--overdue]` → one line per task: `[x] 3 Buy milk #home #shop (due 2026-11-20)`;
  `[ ]` for pending; tags each prefixed by `#` in stored order; ` (due ...)` only when due is set; no tasks → prints `no tasks`
- Errors (`ValidationError`, `TaskNotFound`, bad date): print `error: <message>` to `err` and return 1. Success returns 0.
- argparse usage errors return 2 (do not let SystemExit escape `main`).
