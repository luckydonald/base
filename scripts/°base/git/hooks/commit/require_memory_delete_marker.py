#!/usr/bin/env python3
"""Require explicit commit-message markers for memory file deletions.

Other tools import `check_message` from this script. Raise `API_VERSION` when its signature or result changes.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import TypedDict


API_VERSION = 1
MEMORY_DIRS = ("ai/memory/", "ai/°base/memory/")
MARKER_PREFIX = "Deleted Memory: "


class MissingMarker(TypedDict):
    marker: str
    paths: list[str]


class MessageCheck(TypedDict):
    missing: list[MissingMarker]
    message: str


def deleted_memories(root: Path) -> dict[str, list[str]]:
    """The staged memory deletions in `root`, as file names with their paths."""
    result = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "--diff-filter=D", "-z", "--"],
        cwd=root,
        capture_output=True,
    )
    deleted: dict[str, list[str]] = {}
    for raw in result.stdout.decode("utf-8", errors="surrogateescape").split("\0"):
        if not raw.endswith(".md"):
            continue
        if any(raw.startswith(prefix) for prefix in MEMORY_DIRS):
            deleted.setdefault(Path(raw).name, []).append(raw)
    return dict(sorted(deleted.items()))


def append_markers(message: str, markers: list[str]) -> str:
    """Add `markers` as the final lines, after one empty line or to the marker block already there."""
    if not markers:
        return message
    text = message.rstrip("\n")
    block = "\n".join(markers) + "\n"
    if not text:
        return block
    last_block = text.split("\n\n")[-1].splitlines()
    separator = "\n" if all(line.startswith(MARKER_PREFIX) for line in last_block) else "\n\n"
    return text + separator + block


def check_message(root: Path, message: str) -> MessageCheck:
    """Report the markers `message` lacks for the staged deletions in `root`, and the message including them."""
    lines = set(message.splitlines())
    missing: list[MissingMarker] = [
        {"marker": MARKER_PREFIX + name, "paths": paths}
        for name, paths in deleted_memories(root).items()
        if MARKER_PREFIX + name not in lines
    ]
    return {"missing": missing, "message": append_markers(message, [item["marker"] for item in missing])}


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if len(args) != 1:
        print("Expected exactly one commit message filename.", file=sys.stderr)
        return 2

    message = Path(args[0]).read_text(encoding="utf-8")
    missing = check_message(Path.cwd(), message)["missing"]
    if not missing:
        return 0

    print("Memory deletions require explicit commit-message markers.", file=sys.stderr)
    print("Place each marker as a standalone final line after one empty line:", file=sys.stderr)
    for item in missing:
        print(item["marker"], file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
