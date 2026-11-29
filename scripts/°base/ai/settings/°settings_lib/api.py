"""Run the settings sync from another program, for the commit that is about to be made.

`sync` returns plain data, so that a caller needs no knowledge of the settings
files. It never prompts or prints and leaves `~/.codex/config.toml` alone.
Raise `API_VERSION` whenever the signature or the returned shape changes.
"""
from __future__ import annotations

import contextlib
import difflib
import io
import json
import os
import re
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from . import cli, json_io, paths

API_VERSION = 1

# Totals in the generated Codex rules, which change whenever an entry is added.
_GENERATED_COUNT = re.compile(r"# \d+ command permission\(s\) could not be translated ")


def sync(root: Path, *, apply: bool) -> dict[str, Any]:
    """Sync the settings of the repository at `root` if the staged changes touch a managed path.

    Returns `{"files": [...]}`: every file the sync changes, plus files with unstaged edits which are part of
    the pending commit or rendered by the sync, such as the output of a sync which was run but not staged.
    Each one has

    - `path`: relative to `root`,
    - `diff`: from the staged content to the result,
    - `committed`: false for ignored files, which are written but never staged,
    - `removed`: staged or unstaged entries the result lacks,
    - `restored`: entries the pending commit removes and the result brings back.

    With `apply`, the files are written and the committed ones staged.
    """
    with contextlib.chdir(root), contextlib.redirect_stdout(io.StringIO()):
        staged = {path for path in _changed("--cached") if paths.is_managed(Path(path))}
        if not staged or _git("ls-files", "--unmerged"):
            return {"files": []}
        # end if
        changed = _run(apply=False)
        pending = (_changed() | _untracked()) & (staged | {Path(path).as_posix() for path in json_io.TARGETS})
        files = [_describe(path) for path in sorted(changed | pending)]
        if apply:
            changed |= _run(apply=True)
            # A directory that became a symlink is staged as a whole, Git refuses paths leading through the link.
            replaced = {Path(link) for link in json_io.CHANGE_LINKS}
            committed = [
                path for path in sorted(changed | pending)
                if not _is_ignored(path) and not any(parent in replaced for parent in Path(path).parents)
            ]
            if committed:
                _git("add", "--all", "--", *committed, check=True)
            # end if
        # end if
        return {"files": files}
    # end with
# end def


def _run(*, apply: bool) -> set[str]:
    json_io.clear_changes()
    main, local, skills = cli.sync_layers(apply, None)
    return {Path(path).as_posix() for path in (*main, *local, *skills)}


def _process(*args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", "--literal-pathspecs", *args], capture_output=True, check=False)


def _git(*args: str, check: bool = False) -> str | None:
    """The output of a Git command, or `None` if it failed and `check` is off."""
    result = _process(*args)
    if result.returncode:
        if check:
            raise RuntimeError(result.stderr.decode("utf-8", errors="replace").strip() or f"git {args[0]} failed")
        # end if
        return None
    # end if
    # The report has to be valid text, escapes keep different bytes different.
    return result.stdout.decode("utf-8", errors="backslashreplace")


def _changed(*flags: str) -> set[str]:
    output = _git("diff", *flags, "--name-only", "-z", "--no-renames", check=True) or ""
    return {path for path in output.split("\0") if path}


def _untracked() -> set[str]:
    output = _git("ls-files", "--others", "--exclude-standard", "-z", check=True) or ""
    return {path for path in output.split("\0") if path}


def _is_ignored(path: str) -> bool:
    # `check-ignore` takes no literal pathspec flag and reports tracked files as not ignored.
    return subprocess.run(["git", "check-ignore", "--quiet", "--", path], check=False).returncode == 0


def _worktree_text(path: Path) -> str | None:
    if path.is_symlink():
        return os.readlink(path)
    # end if
    if not path.is_file():
        return None
    # end if
    return path.read_text(encoding="utf-8", errors="backslashreplace")


def _describe(path: str) -> dict[str, Any]:
    target = Path(path)
    head = _git("show", f"HEAD:{path}") if _git("cat-file", "-t", f"HEAD:{path}") == "blob\n" else None
    index = _git("show", f":{path}") if _git("cat-file", "-t", f":{path}") == "blob\n" else None
    worktree = _worktree_text(target)
    note = json_io.CHANGE_DIFFS.get(path, "")
    result = json_io.CHANGE_TEXTS.get(path, None if note else worktree)
    replaced = path in json_io.CHANGE_LINKS and target.exists() and not target.is_symlink()
    if note and path not in json_io.CHANGE_TEXTS:
        diff = note  # a copy, which has no text to compare
        removed: set[str] = set()
        restored: set[str] = set()
    else:
        diff = "".join(difflib.unified_diff(
            (index or "").splitlines(keepends=True),
            (result or "").splitlines(keepends=True),
            fromfile="/dev/null" if index is None else f"a/{path}",
            tofile="/dev/null" if result is None else f"b/{path}",
        ))
        kept = _entries(path, result)
        staged = _entries(path, index)
        removed = (staged | _entries(path, worktree)) - kept
        restored = (_entries(path, head) - staged) & kept
    # end if
    if replaced:
        removed.add("the existing files are replaced by a symlink")
    # end if
    return {
        "path": path,
        "diff": diff,
        "committed": not _is_ignored(path),
        "removed": sorted(removed),
        "restored": sorted(restored),
    }


def _entries(path: str, text: str | None) -> set[str]:
    """The content of a file as an unordered set, so that moving or deduplicating loses nothing."""
    if text is None:
        return set()
    # end if
    if path.endswith(".json"):
        try:
            return set(_json_entries(json.loads(text), ""))
        except ValueError:
            pass  # compare an invalid file line by line
        # end try
    # end if
    lines = (line.strip() for line in text.splitlines())
    return {line for line in lines if line and not _GENERATED_COUNT.match(line)}


def _json_entries(value: Any, key: str) -> Iterator[str]:
    if isinstance(value, dict):
        for name, item in value.items():
            yield from _json_entries(item, f"{key}.{name}" if key else name)
        # end for
    elif isinstance(value, list):
        for item in value:
            yield f"{key}[]: {json.dumps(item, sort_keys=True, ensure_ascii=False)}"
        # end for
    else:
        yield f"{key}: {json.dumps(value, ensure_ascii=False)}"
    # end if
