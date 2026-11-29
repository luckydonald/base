#!/usr/bin/env python3
"""Tag a commit as a backup, so it stays reachable (and thus
safe from `git gc`) even if the branch it's on gets reset, rebased away from,
or deleted.

Tag name: `bak/<full-commit-hash>`.

Usage:
    python3 scripts/°base/git/tag-backup.py [commit-ish]
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ref", metavar="commit-ish", nargs="?", default="HEAD", help="commit to back up")
    parser.add_argument("-C", "--cwd", type=Path, help="run Git in this checkout")
    removal = parser.add_mutually_exclusive_group()
    removal.add_argument(
        "--remove-old-tags",
        "--remove-tags",
        "--remove-old",
        "--rm-old",
        "--rm-tags",
        "--rm",
        dest="remove_old_tags",
        action="store_true",
        help="remove tags that point to ancestors of the new backup tag",
    )
    removal.add_argument(
        "--no-remove-old-tags",
        "--no-remove-tags",
        "--no-remove-old",
        "--no-rm-old",
        "--no-rm-tags",
        "--no-rm",
        dest="remove_old_tags",
        action="store_false",
        help="do not offer to remove ancestor tags, even interactively",
    )
    parser.set_defaults(remove_old_tags=None)
    return parser.parse_args(argv)
# end def


def parent_tags(tag: str, cwd: Path | str | None = None) -> list[str]:
    result = subprocess.run(
        ["git", "tag", "--list", "bak/*", "--merged", tag],
        cwd=cwd,
        check=True,
        text=True,
        capture_output=True,
    )
    return [candidate for candidate in result.stdout.splitlines() if candidate != tag]
# end def


def should_remove_tag(tag: str) -> bool:
    try:
        answer = input(f"Remove old tag {tag}? (Y/n) ").strip().lower()
    except EOFError:
        return False
    # end try
    return answer in {"", "y", "yes"}
# end def


def remove_parent_tags(tag: str, interactive: bool, cwd: Path | str | None = None) -> int:
    print("Checking for parent commits having older backup tags…")
    for old_tag in parent_tags(tag, cwd):
        print(f"Found old backup tag: {old_tag!r}")
        if interactive and not should_remove_tag(old_tag):
            continue
        # end if
        result = subprocess.run(["git", "tag", "--delete", old_tag], cwd=cwd)
        if result.returncode != 0:
            print(f"Failed to delete backup tag: {old_tag!r}")
            return result.returncode
        # end if
    # end for
    print("Tag cleanup done.")
    return 0
# end def


def create_backup_tag(
    ref: str = "HEAD", cwd: Path | str | None = None, remove_old: bool = False,
) -> str:
    """Create and return the backup tag for a commit in the given checkout."""
    sha = subprocess.run(
        ["git", "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}"],
        cwd=cwd, check=True, text=True, capture_output=True,
    ).stdout.strip()
    tag = f"bak/{sha}"
    existing = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", f"refs/tags/{tag}^{{commit}}"],
        cwd=cwd, capture_output=True, text=True,
    )
    if existing.returncode or existing.stdout.strip() != sha:
        command = ["git", "tag", "--no-sign", "--force", tag, sha]
        subprocess.run(command, cwd=cwd, check=True)
    # end if

    if remove_old:
        result = remove_parent_tags(tag, interactive=False, cwd=cwd)
        if result:
            raise subprocess.CalledProcessError(result, ["git", "tag", "--delete"])
        # end if
    # end if
    return tag
# end def


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        tag = create_backup_tag(args.ref, cwd=args.cwd)
    except subprocess.CalledProcessError as error:
        if error.stderr:
            print(error.stderr, end="", file=sys.stderr)
        # end if
        return error.returncode
    # end try

    print(f"Tagged {args.ref} ({tag.removeprefix('bak/')}) as {tag}")
    interactive = sys.stdin.isatty()
    if args.remove_old_tags is False or (args.remove_old_tags is None and not interactive):
        return 0
    # end if
    return remove_parent_tags(tag, interactive=interactive and args.remove_old_tags is None, cwd=args.cwd)
# end def


if __name__ == "__main__":
    sys.exit(main())
