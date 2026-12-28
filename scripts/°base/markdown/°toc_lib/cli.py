from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional

from .toc import TocError, update_toc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Write or update the table of contents below the first headline of Markdown files.",
    )
    parser.add_argument("files", metavar="FILE", nargs="+", type=Path, help="Markdown file to update in place")
    parser.add_argument("--check", action="store_true", help="write nothing, exit with 1 if a ToC is missing or outdated")
    return parser


def update_file(path: Path, check: bool = False) -> bool:
    """Update one file, and return whether its ToC was missing or outdated."""
    old = path.read_bytes().decode("utf-8")  # bytes, so that the line ends stay as they are
    new = update_toc(old)
    if new == old:
        return False
    if not check:
        path.write_bytes(new.encode("utf-8"))
    return True


def main(argv: Optional[list[str]] = None) -> int:
    """Exit code 0 if all is well, 1 if `--check` found an outdated ToC, 2 if a file could not be processed."""
    args = build_parser().parse_args(argv)
    outdated = failed = False
    for path in args.files:
        try:
            changed = update_file(path, args.check)
        except (OSError, UnicodeDecodeError, TocError) as error:
            print(f"{path}: {error}", file=sys.stderr)
            failed = True
            continue
        outdated = outdated or changed
        print(f"{path}: {('outdated' if args.check else 'updated') if changed else 'unchanged'}")
    if failed:
        return 2
    return 1 if args.check and outdated else 0
