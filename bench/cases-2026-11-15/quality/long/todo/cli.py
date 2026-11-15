from __future__ import annotations

import argparse
import datetime
import sys
from typing import TextIO

from todo.models import ValidationError
from todo.service import TaskNotFound, TodoService


def main(argv: list[str], service: TodoService, out: TextIO = sys.stdout, err: TextIO = sys.stderr) -> int:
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
    list_parser.add_argument("--all", action="store_true", dest="all_status")
    list_parser.add_argument("--done", action="store_true", dest="done_status")
    list_parser.add_argument("--tag", default=None)
    list_parser.add_argument("--overdue", action="store_true")

    try:
        args = parser.parse_args(argv)
    except SystemExit as e:
        return e.code if e.code is not None else 2

    try:
        if args.command == "add":
            due = datetime.date.fromisoformat(args.due) if args.due else None
            task = service.add(args.title, tags=args.tag, due=due)
            out.write(f"added {task.id}\n")
            return 0

        elif args.command == "done":
            task = service.complete(args.id)
            out.write(f"completed {task.id}\n")
            return 0

        elif args.command == "reopen":
            task = service.reopen(args.id)
            out.write(f"reopened {task.id}\n")
            return 0

        elif args.command == "rm":
            service.delete(args.id)
            out.write(f"removed {args.id}\n")
            return 0

        elif args.command == "list":
            status = "all"
            if args.done_status:
                status = "done"
            elif not args.all_status:
                status = "pending"

            tasks = service.list(
                status=status,
                tag=args.tag,
                overdue_only=args.overdue,
            )
            if not tasks:
                out.write("no tasks\n")
            else:
                for t in tasks:
                    done_mark = "[x]" if t.done else "[ ]"
                    line = f"{done_mark} {t.id} {t.title}"
                    if t.tags:
                        line += " " + " ".join(f"#{tag}" for tag in t.tags)
                    if t.due:
                        line += f" (due {t.due.isoformat()})"
                    out.write(line + "\n")
            return 0

        else:
            parser.print_help(err)
            return 2

    except (ValidationError, TaskNotFound) as e:
        err.write(f"error: {e}\n")
        return 1
    except ValueError as e:
        err.write(f"error: {e}\n")
        return 1
