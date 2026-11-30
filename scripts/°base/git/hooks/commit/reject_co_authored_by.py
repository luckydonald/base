#!/usr/bin/env python3
"""Reject commit messages with Co-Authored-By or Claude-Session git trailers.

Git decides what a trailer is, so a message which only mentions one of these names is accepted.
Other tools import `check_message` from this script. Raise `API_VERSION` when its signature or result changes.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import TypedDict


API_VERSION = 1
REJECTED_TRAILERS = ("Co-Authored-By", "Claude-Session")
REJECTION = "Commit message contains disallowed trailer: "
# `require_memory_delete_marker.py` wants these as the final lines, which puts them behind the trailers.
MARKER_PREFIX = "Deleted Memory: "


class MessageCheck(TypedDict):
    removed: list[str]
    message: str
    remaining: list[str]
    rejection: str


def trailer_name(line: str) -> str | None:
    """The disallowed trailer which `line` is written as, whether or not it is in a place where trailers count."""
    key, separator, _ = line.partition(":")
    return key.rstrip() if separator and key.rstrip() in REJECTED_TRAILERS else None


def ends_with_trailers(message: str) -> bool:
    """Whether git sees a trailer block at the end of `message`."""
    # Run inside the repository for its trailer settings, wherever the caller is.
    environment = {key: value for key, value in os.environ.items() if key not in ("GIT_DIR", "GIT_WORK_TREE")}
    result = subprocess.run(
        ["git", "interpret-trailers", "--parse", "--no-divider"],
        input=message.encode("utf-8", errors="surrogateescape"),
        cwd=Path(__file__).resolve().parent,
        env=environment,
        capture_output=True,
        check=True,
    )
    return bool(result.stdout.strip())


def paragraphs(lines: list[str]) -> list[range]:
    """The line numbers of each run of lines which aren't empty."""
    found: list[range] = []
    start: int | None = None
    for index, line in enumerate([*lines, ""]):
        if line.strip():
            start = index if start is None else start
        elif start is not None:
            found.append(range(start, index))
            start = None
    return found


def trailer_lines(message: str) -> dict[int, str]:
    """The line numbers of the disallowed git trailers in `message`, with their names.

    Git only reads the last paragraph. The paragraphs before it count too, as long as all of them are
    trailer blocks, so that an empty line or the memory deletion markers don't hide a trailer.
    The first paragraph is the subject, which never holds trailers.
    """
    lines = message.split("\n")
    if not any(trailer_name(line) for line in lines):
        return {}
    found: dict[int, str] = {}
    for paragraph in reversed(paragraphs(lines)[1:]):
        if all(lines[index].startswith(("#", MARKER_PREFIX)) for index in paragraph):
            continue
        if not ends_with_trailers("\n".join(lines[: paragraph.stop]) + "\n"):
            break
        name: str | None = None
        for index in paragraph:
            # An indented line continues the trailer above it.
            if not lines[index][:1].isspace():
                name = trailer_name(lines[index])
            if name:
                found[index] = name
    return found


def rejected_trailers(message: str) -> list[str]:
    """The disallowed trailers `message` has."""
    names = set(trailer_lines(message).values())
    return [trailer for trailer in REJECTED_TRAILERS if trailer in names]


def remove_trailer_lines(message: str) -> tuple[str, list[str]]:
    """Take the lines of the disallowed trailers out of `message`, and report them.

    Empty lines which end up next to each other are joined.
    """
    rejected = trailer_lines(message)
    if not rejected:
        return message, []
    kept: list[str] = []
    removed: list[str] = []
    after_removal = False
    for index, line in enumerate(message.split("\n")):
        if index in rejected:
            removed.append(line)
            after_removal = True
            continue
        if after_removal and not line.strip() and not kept[-1].strip():
            continue
        after_removal = False
        kept.append(line)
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
