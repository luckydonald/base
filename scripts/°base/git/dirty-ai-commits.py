#!/usr/bin/env python3
"""List automatic `ai:` commits (saved prompts, decisions, plans, todo syncs, …) which were never folded into a work commit.

Commits listed in `ai/°base/.allowed-dirty-commits` or `ai/.allowed-dirty-commits` are skipped.
Those files hold one full commit hash per line and nothing else.

Exit code: 0 if there are none, 1 if some were found, 2 on an error.

Usage:
    scripts/dirty_ai_commits.py                    # the last 200 commits of HEAD
    scripts/dirty_ai_commits.py base/base..HEAD    # exactly this range
    scripts/dirty_ai_commits.py --allow COMMIT…    # record commits which stay as they are
"""
from __future__ import annotations

import argparse
import importlib
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ai" / "hooks"))
commit_style = importlib.import_module("°commit_style_lib")

BASE_ALLOWED_FILE = Path("ai/°base/.allowed-dirty-commits")
PROJECT_ALLOWED_FILE = Path("ai/.allowed-dirty-commits")
DEFAULT_MAX_COUNT = 200
FULL_HASH_RE = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
# The subjects which the hooks and helper scripts write, after an optional `[where]` and issue key.
# A commit with a topic (`[base] topic: ai: Run: …`) or a kept plan (`ai: Plan: …`) is finished work.
AUTO_COMMIT_RE = re.compile(
    r"(?:\[[^\]]*\]\s*)*(?:[A-Z][A-Z0-9_]*-\d+: )?ai: (?:"
    r"updated prompt"
    r"|save (?:[a-z]+ )?decision\b"
    r"|save plan "
    r"|Todo (?:added|updated)$"
    r"|agent \S+ results?$"
    r"|explore \S+ results?$"
    r"|commands? \d+(?:-\d+)? results?$"
    r"|(?:link )?compact "
    r"|record memor(?:y|ies) "
    r"|(?:promoted|demoted|delete) memory "
    r"|sync codex memory"
    r"|remove misassigned codex memory "
    r"|referenced file for task added"
    r"|Updated log file to next issue"
    r")"
)
TODO_SYNC_RE = re.compile(r"(?:\[[^\]]*\]\s*)*\[TODOs\] ")


class DirtyCommitsError(RuntimeError):
    """A problem which is reported to the user without a traceback."""


@dataclass(frozen=True)
class Commit:
    sha: str
    date: str
    subject: str
    pushed: bool


def git(*args: str, cwd: Path) -> str:
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if result.returncode != 0:
        raise DirtyCommitsError(result.stderr.strip() or f"git {args[0]} failed")
    return result.stdout


def is_auto_commit(subject: str) -> bool:
    return bool(AUTO_COMMIT_RE.match(subject) or TODO_SYNC_RE.match(subject))


def read_allowed(root: Path) -> set[str]:
    allowed: set[str] = set()
    for relative in (BASE_ALLOWED_FILE, PROJECT_ALLOWED_FILE):
        path = root / relative
        if not path.is_file():
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            entry = line.strip()
            if entry and not FULL_HASH_RE.fullmatch(entry):
                raise DirtyCommitsError(f"{relative}:{number}: expected one full commit hash, found {entry!r}")
            if entry:
                allowed.add(entry)
    return allowed


def find_dirty(root: Path, revisions: str | None = None, max_count: int = DEFAULT_MAX_COUNT) -> list[Commit]:
    """Dirty commits from new to old. `max_count` limits how far to look back when no range is given."""
    selection = [revisions] if revisions else [f"--max-count={max_count}", "HEAD"]
    log = git("log", "--no-merges", "--format=%H%x1f%cs%x1f%s", *selection, "--", cwd=root)
    unpushed = set(git("rev-list", "HEAD", "--not", "--remotes", cwd=root).split())
    allowed = read_allowed(root)
    commits: list[Commit] = []
    for line in log.splitlines():
        sha, date, subject = line.split("\x1f", 2)
        if is_auto_commit(subject) and sha not in allowed:
            commits.append(Commit(sha, date, subject, sha not in unpushed))
    return commits


def allow(root: Path, revisions: list[str]) -> None:
    """Record commits in the file of this repository: the base's own one, or the one of the consuming project."""
    relative = BASE_ALLOWED_FILE if commit_style._is_inside_base_repo(root) else PROJECT_ALLOWED_FILE
    shas = [
        git("rev-parse", "--verify", "--end-of-options", f"{revision}^{{commit}}", cwd=root).strip() for revision in revisions
    ]
    known = read_allowed(root)
    new = [sha for sha in dict.fromkeys(shas) if sha not in known]
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    old = path.read_text(encoding="utf-8") if path.is_file() else ""
    if old and not old.endswith("\n"):
        old += "\n"
    path.write_text(old + "".join(f"{sha}\n" for sha in new), encoding="utf-8")
    print(f"{relative}: added {len(new)}, already known {len(set(shas)) - len(new)}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("range", nargs="?", help="revision range to check instead of the newest commits of HEAD")
    parser.add_argument("-C", "--cwd", type=Path, default=Path("."), help="run in this checkout")
    parser.add_argument("-n", "--max-count", type=int, default=DEFAULT_MAX_COUNT, help="how many commits to look at without a range")
    parser.add_argument("--allow", metavar="COMMIT", nargs="+", help="record commits which stay as they are, and list nothing")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        root = Path(git("rev-parse", "--show-toplevel", cwd=args.cwd).rstrip("\n"))
        if args.allow:
            allow(root, args.allow)
            return 0
        commits = find_dirty(root, args.range, args.max_count)
    except (DirtyCommitsError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    for commit in commits:
        print(f"{'pushed  ' if commit.pushed else 'unpushed'} {commit.sha} {commit.date} {commit.subject}")
    return 1 if commits else 0


if __name__ == "__main__":
    raise SystemExit(main())
