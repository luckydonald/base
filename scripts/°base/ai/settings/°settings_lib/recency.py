"""Rank settings sources by how recently their content changed.

File modification times alone are misleading: a checkout or a rebase rewrites
files without changing their content. So a file with uncommitted changes ranks
above every committed one, and committed files rank by their last commit time.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

# `(1, mtime)` for uncommitted content, `(0, commit time)` for committed content.
Rank = tuple[int, float]


def _git(*args: str) -> str | None:
    result = subprocess.run(["git", "--literal-pathspecs", *args], capture_output=True, text=True, check=False)
    return result.stdout if result.returncode == 0 else None


def source_rank(path: Path) -> Rank:
    """Rank an existing file. Ignored files, untracked files and files outside the repository of the
    current directory count as uncommitted."""
    uncommitted = (1, path.stat().st_mtime)
    # Git refuses paths that lead through a symlinked directory, such as a mirrored skill.
    name = os.path.relpath(path.resolve(), Path.cwd().resolve())
    if _git("ls-files", "--error-unmatch", "--", name) is None:
        return uncommitted
    if _git("status", "--porcelain", "--", name) != "":
        return uncommitted
    committed = (_git("log", "-1", "--format=%ct", "--", name) or "").strip()
    return (0, float(committed)) if committed else uncommitted
