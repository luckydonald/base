#!/usr/bin/env python3
"""Reject commit messages containing Co-Authored-By or Claude-Session trailers.

Other tools import `check_message` from this script. Raise `API_VERSION` when its signature or result changes.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import TypedDict


API_VERSION = 1
REJECTED_TRAILERS = ("Co-Authored-By", "Claude-Session")
REJECTION = "Commit message contains disallowed trailer: "


class MessageCheck(TypedDict):
    removed: list[str]
    message: str
    remaining: list[str]
    rejection: str


def rejected_trailers(message: str) -> list[str]:
    """The disallowed trailer names found anywhere in `message`."""
    return [trailer for trailer in REJECTED_TRAILERS if trailer in message]


def remove_trailer_lines(message: str) -> tuple[str, list[str]]:
    """Take the lines which are a disallowed trailer out of `message`, and report them.

    The subject line stays, and so does a line which only mentions a trailer.
    Empty lines which end up next to each other are joined.
    """
    subject, *lines = message.split("\n")
    kept = [subject]
    removed: list[str] = []
    after_removal = False
    for line in lines:
        if any(line.startswith(trailer + ":") for trailer in REJECTED_TRAILERS):
            removed.append(line)
            after_removal = True
            continue
        if after_removal and not line.strip() and not kept[-1].strip():
            continue
        after_removal = False
        kept.append(line)
    if not removed:
        return message, []
    return "\n".join(kept).rstrip("\n") + "\n", removed


def check_message(message: str) -> MessageCheck:
    """Report what removing the trailer lines of `message` leaves.

    `remaining` names the trailers the result would still be rejected for.
    `rejection` is the text which `main` prints in front of a rejected trailer.
    """
    cleaned, removed = remove_trailer_lines(message)
    return {"removed": removed, "message": cleaned, "remaining": rejected_trailers(cleaned), "rejection": REJECTION}


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if len(args) != 1:
        print("Expected exactly one commit message filename.", file=sys.stderr)
        return 2

    message = Path(args[0]).read_text(encoding="utf-8")
    hits = rejected_trailers(message)
    if hits:
        print(REJECTION + hits[0], file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
