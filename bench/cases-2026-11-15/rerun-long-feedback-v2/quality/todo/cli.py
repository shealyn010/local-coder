from __future__ import annotations

import argparse
import datetime as dt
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
    """Entry point for the CLI.

    Returns 0 on success, 1 on application errors, 2 on usage errors.
    """
    parser = argparse.ArgumentParser(prog="todo")
    subparsers = parser.add_subparsers(dest="command")

    # -- add ---------------------------------------------------------------
    add_p = subparsers.add_parser("add")
    add_p.add_argument("title")
    add_p.add_argument("--tag", action="append", default=[])
    add_p.add_argument("--due", default=None)

    # -- done --------------------------------------------------------------
    done_p = subparsers.add_parser("done")
    done_p.add_argument("id", type=int)

    # -- reopen ------------------------------------------------------------
    reopen_p = subparsers.add_parser("reopen")
    reopen_p.add_argument("id", type=int)

    # -- rm ----------------------------------------------------------------
    rm_p = subparsers.add_parser("rm")
    rm_p.add_argument("id", type=int)

    # -- list --------------------------------------------------------------
    list_p = subparsers.add_parser("list")
    list_p.add_argument("--all", action="store_true")
    list_p.add_argument("--done", action="store_true")
    list_p.add_argument("--tag", default=None)
    list_p.add_argument("--overdue", action="store_true")

    try:
        args = parser.parse_args(argv)
    except SystemExit:
        return 2

    # -- dispatch ----------------------------------------------------------
    if args.command == "add":
        try:
            due = dt.date.fromisoformat(args.due) if args.due else None
            task = service.add(args.title, tags=args.tag, due=due)
            out.write(f"added {task.id}\n")
            return 0
        except (ValidationError, ValueError) as exc:
            err.write(f"error: {exc}\n")
            return 1

    if args.command == "done":
        try:
            task = service.complete(args.id)
            out.write(f"completed {task.id}\n")
            return 0
        except TaskNotFound as exc:
            err.write(f"error: {exc}\n")
            return 1

    if args.command == "reopen":
        try:
            task = service.reopen(args.id)
            out.write(f"reopened {task.id}\n")
            return 0
        except TaskNotFound as exc:
            err.write(f"error: {exc}\n")
            return 1

    if args.command == "rm":
        try:
            service.delete(args.id)
            out.write(f"removed {args.id}\n")
            return 0
        except TaskNotFound as exc:
            err.write(f"error: {exc}\n")
            return 1

    if args.command == "list":
        try:
            if args.all:
                status: str = "all"
            elif args.done:
                status = "done"
            else:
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
                    mark = "[x]" if t.done else "[ ]"
                    tags_str = " " + " ".join(f"#{tag}" for tag in t.tags) if t.tags else ""
                    due_str = f" (due {t.due.isoformat()})" if t.due else ""
                    out.write(f"{mark} {t.id} {t.title}{tags_str}{due_str}\n")
            return 0
        except Exception as exc:
            err.write(f"error: {exc}\n")
            return 1

    # No recognised sub-command
    parser.print_usage(err)
    return 2
