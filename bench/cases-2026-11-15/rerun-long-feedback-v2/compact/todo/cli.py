from __future__ import annotations

import argparse
import datetime
import sys
from typing import TextIO

from todo.models import ValidationError
from todo.service import TaskNotFound, TodoService


def main(
    argv: list[str],
    service: TodoService,
    out: TextIO = sys.stdout,
    err: TextIO = sys.stderr,
) -> int:
    """CLI entry point for the todo application."""
    parser = argparse.ArgumentParser(prog="todo")
    subparsers = parser.add_subparsers(dest="command")

    add_parser = subparsers.add_parser("add")
    add_parser.add_argument("title")
    add_parser.add_argument("--tag", action="append", default=[])
    add_parser.add_argument("--due", default=None)

    done_parser = subparsers.add_parser("done")
    done_parser.add_argument("id", type=int)

    reopen_parser = subparsers.add_parser("reopen")
    reopen_parser.add_argument("id", type=int)

    rm_parser = subparsers.add_parser("rm")
    rm_parser.add_argument("id", type=int)

    list_parser = subparsers.add_parser("list")
    list_parser.add_argument("--all", action="store_true")
    list_parser.add_argument("--done", action="store_true")
    list_parser.add_argument("--tag", default=None)
    list_parser.add_argument("--overdue", action="store_true")

    try:
        args = parser.parse_args(argv)
    except SystemExit as e:
        return e.code if e.code is not None else 2

    if not args.command:
        parser.print_help(err)
        return 2

    try:
        if args.command == "add":
            due = datetime.date.fromisoformat(args.due) if args.due else None
            task = service.add(args.title, tags=args.tag, due=due)
            out.write(f"added {task.id}\n")

        elif args.command == "done":
            task = service.complete(args.id)
            out.write(f"completed {task.id}\n")

        elif args.command == "reopen":
            task = service.reopen(args.id)
            out.write(f"reopened {task.id}\n")

        elif args.command == "rm":
            service.delete(args.id)
            out.write(f"removed {args.id}\n")

        elif args.command == "list":
            status = "all" if args.all else ("done" if args.done else "pending")
            tasks = service.list(status=status, tag=args.tag, overdue_only=args.overdue)
            if not tasks:
                out.write("no tasks\n")
            else:
                for t in tasks:
                    check = "x" if t.done else " "
                    parts = [f"[{check}] {t.id} {t.title}"]
                    if t.tags:
                        parts.append(" ".join(f"#{tag}" for tag in t.tags))
                    if t.due:
                        parts.append(f"(due {t.due})")
                    out.write(" ".join(parts) + "\n")

    except ValidationError as e:
        err.write(f"error: {e}\n")
        return 1
    except TaskNotFound as e:
        err.write(f"error: {e}\n")
        return 1
    except ValueError as e:
        err.write(f"error: {e}\n")
        return 1

    return 0
