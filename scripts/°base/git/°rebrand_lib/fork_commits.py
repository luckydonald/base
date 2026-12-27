"""Fork-only commits: the fork's own commits on top of a rewritten upstream tip, replayed onto the next tip.

They are not rewritten: author, committer, dates and message stay, only the parent and the tree change.
The replay is a three-way tree merge (`git merge-tree --write-tree`), so it never touches a work tree,
and it is deterministic, so replaying the same commits onto the same tip always gives the same shas.
"""
from __future__ import annotations

import subprocess
from collections.abc import Set
from dataclasses import dataclass
from pathlib import Path

from .objects import ObjectReader, ObjectWriter, join_object, split_object
from .rewrite import SIGNATURE_HEADERS


@dataclass(frozen=True)
class ForkCommits:
    """Where a fork branch left the rewritten history, and its own commits after that point (oldest first)."""

    base: str  # the rewritten upstream commit the fork commits sit on; empty when none was found
    commits: tuple[str, ...]
    merge: str = ""  # a fork-only merge commit, which cannot be replayed
# end class


def find_fork_commits(git_dir: Path, tip: str, rewritten: Set[str]) -> ForkCommits:
    """Follow the first parents of `tip` back to the first rewritten upstream commit."""
    output = subprocess.run(
        ["git", f"--git-dir={git_dir}", "rev-list", "--first-parent", "--parents", tip], capture_output=True, text=True, check=True
    ).stdout
    own: list[str] = []
    for line in output.splitlines():
        sha, *parents = line.split()
        if sha in rewritten:
            return ForkCommits(base=sha, commits=tuple(reversed(own)))
        # end if
        if len(parents) > 1:
            return ForkCommits(base="", commits=(), merge=sha)
        # end if
        own.append(sha)
    # end for
    return ForkCommits(base="", commits=())
# end def


def replay(git_dir: Path, reader: ObjectReader, writer: ObjectWriter, commits: tuple[str, ...], onto: str) -> str | None:
    """Replay `commits` onto `onto`; return the new tip, or None when a commit does not apply cleanly."""
    tip = onto
    for sha in commits:
        headers, message = split_object(reader.read(sha)[1])
        parent = dict(headers)[b"parent"].decode("ascii")
        merged = subprocess.run(
            ["git", f"--git-dir={git_dir}", "merge-tree", "--write-tree", f"--merge-base={parent}", tip, sha],
            capture_output=True,
            text=True,
        )
        if merged.returncode != 0:
            return None
        # end if
        tree = merged.stdout.split()[0].encode("ascii")
        new_headers: list[tuple[bytes, bytes]] = []
        for key, value in headers:
            if key in SIGNATURE_HEADERS:
                continue
            # end if
            new_headers.append((key, tree if key == b"tree" else tip.encode("ascii") if key == b"parent" else value))
        # end for
        tip = writer.write("commit", join_object(new_headers, message))
    # end for
    return tip
# end def
