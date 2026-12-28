"""Lets the automatic commits of parallel hook processes wait for each other.

One event can start several hooks at once (a compact runs `PostCompact` and `SessionStart` in the same second).
Without a lock they build their commits on the same `HEAD`, and all but the first one fail to move the branch.
"""

from __future__ import annotations

import contextlib
import fcntl
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

LOCK_NAME = "ai-scoped-commit.lock"
LOCK_TIMEOUT_SECONDS = 10.0
INDEX_TIMEOUT_SECONDS = 3.0
POLL_SECONDS = 0.05

# lock files this process already holds, so nested uses do not wait for themselves.
held_locks: set[Path] = set()


def git_dir(cwd: Path) -> Path | None:
    result = subprocess.run(["git", "-C", str(cwd), "rev-parse", "--absolute-git-dir"], capture_output=True, text=True)
    return Path(result.stdout.strip()) if result.returncode == 0 else None
# end def


@contextlib.contextmanager
def repository_lock(cwd: Path | None = None, *, timeout: float = LOCK_TIMEOUT_SECONDS) -> Iterator[None]:
    # serializes automatic commits per working tree; reentrant within a process, and also usable as a decorator.
    # Never raises for the lock itself and never blocks for good: without a git dir, or after `timeout`, it goes on unlocked.
    gdir = git_dir(cwd or Path.cwd())
    path = gdir / LOCK_NAME if gdir else None
    if path is None or path in held_locks:
        yield
        return
    # end if
    try:
        lock_file = path.open("a")
    except OSError as e:
        print(f"committing without {path}: {e}", file=sys.stderr)
        yield
        return
    # end try
    with lock_file:  # closing the file releases the lock
        deadline = time.monotonic() + timeout
        while True:
            try:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as e:
                if time.monotonic() >= deadline:
                    print(f"committing without {path}: {e}", file=sys.stderr)
                    break
                # end if
            # end try
            time.sleep(POLL_SECONDS)
        # end while
        held_locks.add(path)
        try:
            yield
        finally:
            held_locks.discard(path)
        # end try
    # end with
# end def


def wait_for_index(cwd: Path, *, timeout: float = INDEX_TIMEOUT_SECONDS) -> None:
    # gives another git process, which does not know our lock, a moment to finish with the index.
    gdir = git_dir(cwd)
    if gdir is None:
        return
    # end if
    deadline = time.monotonic() + timeout
    while (gdir / "index.lock").exists() and time.monotonic() < deadline:
        time.sleep(POLL_SECONDS)
    # end while
# end def
