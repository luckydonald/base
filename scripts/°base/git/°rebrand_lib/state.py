"""The persistent old→new mapping, kept as a commit on `refs/rebrand/state` inside the fork.

The state commit's tree holds three files:

- `commit-map`: one `<upstream sha> <fork sha>` line per rewritten commit, sorted,
- `refs`: one `<fork ref> <fork sha>` line per ref the tool manages, so it only ever moves or deletes its own refs,
- `fingerprint`: the hash of the rewrite settings the map was built with.

The state ref moves in the same `git update-ref --stdin` transaction as the fork's refs, and every state commit
keeps the previous one as its parent, so the mapping has a history and can never be half-written.
Since the rewrite is deterministic, a lost state is rebuilt to the same shas by a `--full` run.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

from .objects import ObjectReader, ObjectWriter, TreeEntry, format_tree, git, parse_tree, split_object

STATE_REF: str = "refs/rebrand/state"
STATE_IDENT: bytes = b"rebrand-fork <rebrand-fork@localhost>"
BLOB_MODE: bytes = b"100644"


@dataclass
class State:
    commit_map: dict[str, str] = field(default_factory=dict)
    refs: dict[str, str] = field(default_factory=dict)
    fingerprint: str = ""
    sha: str = ""  # the state commit this was loaded from, empty when there is none

    def serialize(self) -> dict[str, bytes]:
        return {
            "commit-map": "".join(f"{old} {new}\n" for old, new in sorted(self.commit_map.items())).encode("ascii"),
            "refs": "".join(f"{ref} {sha}\n" for ref, sha in sorted(self.refs.items())).encode("utf-8"),
            "fingerprint": f"{self.fingerprint}\n".encode("ascii"),
        }
    # end def
# end class


def parse_pairs(data: bytes) -> dict[str, str]:
    pairs: dict[str, str] = {}
    for line in data.decode("utf-8").splitlines():
        if line.strip():
            key, value = line.rsplit(" ", 1)
            pairs[key] = value
        # end if
    # end for
    return pairs
# end def


def load_state(git_dir: Path, reader: ObjectReader) -> State:
    sha = git(git_dir, "rev-parse", "--verify", "--quiet", STATE_REF, check=False).strip()
    if not sha:
        return State()
    # end if
    headers = split_object(reader.read(sha)[1])[0]
    tree = dict(headers)[b"tree"].decode("ascii")
    files = {entry.name.decode("utf-8"): reader.read(entry.sha)[1] for entry in parse_tree(reader.read(tree)[1])}
    return State(
        commit_map=parse_pairs(files.get("commit-map", b"")),
        refs=parse_pairs(files.get("refs", b"")),
        fingerprint=files.get("fingerprint", b"").decode("ascii").strip(),
        sha=sha,
    )
# end def


def write_state_commit(writer: ObjectWriter, state: State, summary: str) -> str:
    entries = [TreeEntry(mode=BLOB_MODE, name=name.encode("utf-8"), sha=writer.write("blob", data)) for name, data in state.serialize().items()]
    tree = writer.write("tree", format_tree(entries))
    stamp = f" {int(time.time())} +0000".encode("ascii")
    lines = [b"tree " + tree.encode("ascii")]
    if state.sha:
        lines.append(b"parent " + state.sha.encode("ascii"))
    # end if
    lines += [b"author " + STATE_IDENT + stamp, b"committer " + STATE_IDENT + stamp]
    return writer.write("commit", b"\n".join(lines) + b"\n\nrebrand state: " + summary.encode("utf-8") + b"\n")
# end def
