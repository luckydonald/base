"""Raw git object access: read through `git cat-file --batch`, write loose objects, parse and format trees."""
from __future__ import annotations

import hashlib
import os
import subprocess
import tempfile
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import IO

TREE_MODE: bytes = b"40000"
SYMLINK_MODE: bytes = b"120000"
GITLINK_MODE: bytes = b"160000"


def git(git_dir: Path, *args: str, check: bool = True) -> str:
    result = subprocess.run(["git", f"--git-dir={git_dir}", *args], capture_output=True, text=True)
    if check and result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    # end if
    return result.stdout
# end def


class BatchProcess:
    """A long-running `git cat-file` process."""

    def __init__(self, git_dir: Path, mode: str) -> None:
        self.process = subprocess.Popen(
            ["git", f"--git-dir={git_dir}", "cat-file", mode],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )
    # end def

    @property
    def stdin(self) -> IO[bytes]:
        assert self.process.stdin is not None
        return self.process.stdin
    # end def

    @property
    def stdout(self) -> IO[bytes]:
        assert self.process.stdout is not None
        return self.process.stdout
    # end def

    def request(self, sha: str) -> bytes:
        self.stdin.write(sha.encode("ascii") + b"\n")
        self.stdin.flush()
        return self.stdout.readline().rstrip(b"\n")
    # end def

    def close(self) -> None:
        self.stdin.close()
        self.process.wait()
    # end def
# end class


class ObjectReader:
    def __init__(self, git_dir: Path) -> None:
        self.batch = BatchProcess(git_dir, "--batch")
    # end def

    def read(self, sha: str) -> tuple[str, bytes]:
        header = self.batch.request(sha)
        parts = header.split(b" ")
        if len(parts) != 3:
            raise KeyError(f"object {sha} not found: {header.decode('utf-8', 'replace')}")
        # end if
        size = int(parts[2])
        data = self.batch.stdout.read(size + 1)[:size]
        return parts[1].decode("ascii"), data
    # end def

    def close(self) -> None:
        self.batch.close()
    # end def
# end class


class ObjectWriter:
    """Writes loose objects into a repository, skipping objects it already has."""

    def __init__(self, git_dir: Path) -> None:
        self.objects_dir = Path(git(git_dir, "rev-parse", "--git-path", "objects").strip())
        if not self.objects_dir.is_absolute():
            self.objects_dir = git_dir / self.objects_dir
        # end if
        self.checker = BatchProcess(git_dir, "--batch-check")
        self.known: set[str] = set()
        self.written = 0
    # end def

    def has(self, sha: str) -> bool:
        if sha in self.known:
            return True
        # end if
        if not self.checker.request(sha).endswith(b" missing"):
            self.known.add(sha)
            return True
        # end if
        return False
    # end def

    def write(self, kind: str, data: bytes) -> str:
        raw = f"{kind} {len(data)}".encode("ascii") + b"\0" + data
        sha = hashlib.sha1(raw).hexdigest()
        if self.has(sha):
            return sha
        # end if
        folder = self.objects_dir / sha[:2]
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / sha[2:]
        if not path.exists():
            handle, temporary = tempfile.mkstemp(dir=folder, prefix="tmp_obj_")
            with os.fdopen(handle, "wb") as file:
                file.write(zlib.compress(raw))
            # end with
            os.chmod(temporary, 0o444)
            os.replace(temporary, path)
            self.written += 1
        # end if
        self.known.add(sha)
        return sha
    # end def

    def close(self) -> None:
        self.checker.close()
    # end def
# end class


@dataclass(frozen=True)
class TreeEntry:
    mode: bytes
    name: bytes
    sha: str

    @property
    def is_tree(self) -> bool:
        return self.mode == TREE_MODE
    # end def

    def sort_key(self) -> bytes:
        return self.name + b"/" if self.is_tree else self.name
    # end def
# end class


def parse_tree(data: bytes) -> list[TreeEntry]:
    entries: list[TreeEntry] = []
    index = 0
    while index < len(data):
        space = data.index(b" ", index)
        nul = data.index(b"\0", space)
        entries.append(TreeEntry(mode=data[index:space], name=data[space + 1 : nul], sha=data[nul + 1 : nul + 21].hex()))
        index = nul + 21
    # end while
    return entries
# end def


def format_tree(entries: list[TreeEntry]) -> bytes:
    ordered = sorted(entries, key=TreeEntry.sort_key)
    return b"".join(entry.mode + b" " + entry.name + b"\0" + bytes.fromhex(entry.sha) for entry in ordered)
# end def


def split_object(data: bytes) -> tuple[list[tuple[bytes, bytes]], bytes]:
    """Split a commit or tag into its headers (continuation lines joined with `\\n`) and its message."""
    head, blank, message = data.partition(b"\n\n")
    if not blank and head.endswith(b"\n"):
        head = head[:-1]
    # end if
    headers: list[tuple[bytes, bytes]] = []
    for line in head.split(b"\n"):
        if line.startswith(b" ") and headers:
            key, value = headers[-1]
            headers[-1] = (key, value + b"\n" + line[1:])
        else:
            key, separator, value = line.partition(b" ")
            headers.append((key, value))
        # end if
    # end for
    return headers, message
# end def


def join_object(headers: list[tuple[bytes, bytes]], message: bytes) -> bytes:
    lines = [key + b" " + value.replace(b"\n", b"\n ") for key, value in headers]
    return b"\n".join(lines) + b"\n\n" + message
# end def
