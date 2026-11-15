from __future__ import annotations

import argparse
import datetime
import sys
from typing import TextIO

from todo.models import ValidationError
from todo.service import TaskNotFound, TodoService
from todo.storage import StorageError


def main(
    argv: list[str],
    service: TodoService,
    out: TextIO = sys.stdout,
    err: TextIO = sys.stderr,
) -> int:
    """Entry point for the CLI application."""
    parser = argparse.ArgumentParser(prog="todo")
    subparsers = parser.add_subparsers(dest="command")

    add_parser = subparsers.add_parser("add")
    add_parser.add_argument("title")
    add_parser.add_argument("--tag", action="append", default=[])
    add_parser.add_argument("--due")

    done_parser = subparsers.add_parser("done")
    done_parser.add_argument("id", type=int)

    reopen_parser = subparsers.add_parser("reopen")
    reopen_parser.add_argument("id", type=int)

    rm_parser = subparsers.add_parser("rm")
    rm_parser.add_argument("id", type=int)

    list_parser = subparsers.add_parser("list")
    list_parser.add_argument("--all", action="store_true")
    list_parser.add_argument("--done", action="store_true")
    list_parser.add_argument("--tag")
    list_parser.add_argument("--overdue", action="store_true")

    try:
        args = parser.parse_args(argv)
    except SystemExit:
        return 2

    if args.command == "add":
        try:
            due = datetime.date.fromisoformat(args.due) if args.due else None
            task = service.add(args.title, args.tag, due)
            out.write(f"added {task.id}\n")
            return 0
        except (ValidationError, StorageError, ValueError) as e:
            err.write(f"error: {e}\n")
            return 1

    elif args.command == "done":
        try:
            task = service.complete(args.id)
            out.write(f"completed {task.id}\n")
            return 0
        except TaskNotFound as e:
            err.write(f"error: {e}\n")
            return 1

    elif args.command == "reopen":
        try:
            task = service.reopen(args.id)
            out.write(f"reopened {task.id}\n")
            return 0
        except TaskNotFound as e:
            err.write(f"error: {e}\n")
            return 1

    elif args.command == "rm":
        try:
            service.delete(args.id)
            out.write(f"removed {args.id}\n")
            return 0
        except TaskNotFound as e:
            err.write(f"error: {e}\n")
            return 1

    elif args.command == "list":
        status = "all" if args.all else ("done" if args.done else "pending")
        tag_filter = args.tag if args.tag else None
        try:
            tasks = service.list(status=status, tag=tag_filter, overdue_only=args.overdue)
            if not tasks:
                out.write("no tasks\n")
                return 0
            for t in tasks:
                mark = "x" if t.done else " "
                tags_str = " ".join(f"#{tg}" for tg in t.tags)
                due_str = f" (due {t.due.isoformat()})" if t.due else ""
                parts = [f"[{mark}] {t.id} {t.title}"]
                if tags_str:
                    parts.append(tags_str)
                if due_str:
                    parts.append(due_str)
                out.write(" ".join(parts) + "\n")
            return 0
        except (ValidationError, StorageError) as e:
            err.write(f"error: {e}\n")
            return 1

    else:
        parser.print_usage(err)
        err.write("error: missing command\n")
        return 1
