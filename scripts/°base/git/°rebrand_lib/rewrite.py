"""Rewrite blobs, trees, commits and tags of the upstream into the fork's object database.

Every output depends only on its input object and the rules, so the same input always gives the same shas.
An object the rules leave unchanged is copied byte for byte, signatures included, so it keeps its sha
(this is how the shared empty root commit survives).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from .config import Identity, RebrandConfig
from .objects import GITLINK_MODE, SYMLINK_MODE, ObjectReader, ObjectWriter, TreeEntry, format_tree, join_object, parse_tree, split_object
from .rules import TextRules, whole_word

LFS_POINTER_PREFIX: bytes = b"version https://git-lfs.github.com/spec/v1\n"
LFS_POINTER_MAX_SIZE: int = 1024
BINARY_SNIFF_SIZE: int = 8000
SIGNATURE_HEADERS: frozenset[bytes] = frozenset({b"gpgsig", b"gpgsig-sha256", b"mergetag"})
IDENT_RE: re.Pattern[bytes] = re.compile(rb"^(.*?) <(.*)> (.*)$", re.DOTALL)
TAG_SIGNATURE_RE: re.Pattern[bytes] = re.compile(rb"-----BEGIN (?:PGP|SSH) SIGNATURE-----.*\Z", re.DOTALL)


def is_binary(data: bytes) -> bool:
    return b"\0" in data[:BINARY_SNIFF_SIZE]
# end def


def is_lfs_pointer(data: bytes) -> bool:
    return len(data) <= LFS_POINTER_MAX_SIZE and data.startswith(LFS_POINTER_PREFIX)
# end def


@dataclass
class IdentityMapper:
    """Maps author, committer and tagger lines of the old identity to the new one, keeping the date."""

    old: Identity
    new: Identity
    owner_re: re.Pattern[bytes]

    def matches(self, name: bytes, email: bytes) -> bool:
        text_name = name.decode("utf-8", "replace").strip()
        text_email = email.decode("utf-8", "replace").strip()
        if self.old.name and text_name.casefold() == self.old.name.casefold():
            return True
        # end if
        if self.old.email and text_email.casefold() == self.old.email.casefold():
            return True
        # end if
        return self.owner_re.search(name) is not None or self.owner_re.search(email) is not None
    # end def

    def apply(self, value: bytes) -> bytes:
        match = IDENT_RE.match(value)
        if match is None or not self.matches(match.group(1), match.group(2)):
            return value
        # end if
        return f"{self.new.name} <{self.new.email}> ".encode("utf-8") + match.group(3)
    # end def
# end class


def path_matches(path: str, patterns: tuple[str, ...]) -> bool:
    pure = PurePosixPath(path)
    return any(pure.full_match(pattern) for pattern in patterns)
# end def


@dataclass
class Rewriter:
    reader: ObjectReader
    writer: ObjectWriter
    rules: TextRules
    identities: IdentityMapper
    keep_paths: tuple[str, ...]
    commit_map: dict[str, str]
    blob_map: dict[tuple[str, bool], str] = field(default_factory=dict)
    tree_map: dict[tuple[str, bytes], str] = field(default_factory=dict)
    tag_map: dict[str, str] = field(default_factory=dict)

    def copy_tree(self, sha: str) -> str:
        """Copy a tree and everything below it unchanged."""
        kind, data = self.reader.read(sha)
        for entry in parse_tree(data):
            if self.writer.has(entry.sha) or entry.mode == GITLINK_MODE:
                continue
            # end if
            if entry.is_tree:
                self.copy_tree(entry.sha)
            else:
                self.writer.write("blob", self.reader.read(entry.sha)[1])
            # end if
        # end for
        return self.writer.write(kind, data)
    # end def

    def rewrite_blob(self, sha: str, symlink: bool) -> str:
        key = (sha, symlink)
        if key in self.blob_map:
            return self.blob_map[key]
        # end if
        kind, data = self.reader.read(sha)
        if symlink or not (is_binary(data) or is_lfs_pointer(data)):
            data = self.rules.apply(data)
        # end if
        new = self.writer.write(kind, data)
        self.blob_map[key] = new
        return new
    # end def

    def rewrite_tree(self, sha: str, path: bytes = b"") -> str:
        key = (sha, path)
        if key in self.tree_map:
            return self.tree_map[key]
        # end if
        kind, data = self.reader.read(sha)
        entries: list[TreeEntry] = []
        names: dict[bytes, bytes] = {}
        for entry in parse_tree(data):
            entry_path = path + b"/" + entry.name if path else entry.name
            if self.keep_paths and path_matches(entry_path.decode("utf-8", "surrogateescape"), self.keep_paths):
                new_name = entry.name
                new_sha = entry.sha if entry.mode == GITLINK_MODE else (
                    self.copy_tree(entry.sha) if entry.is_tree else self.writer.write("blob", self.reader.read(entry.sha)[1])
                )
            else:
                new_name = self.rules.apply(entry.name)
                if entry.mode == GITLINK_MODE:
                    new_sha = entry.sha
                elif entry.is_tree:
                    new_sha = self.rewrite_tree(entry.sha, entry_path)
                else:
                    new_sha = self.rewrite_blob(entry.sha, symlink=entry.mode == SYMLINK_MODE)
                # end if
            # end if
            if new_name in names:
                raise ValueError(
                    f"path collision in {path.decode('utf-8', 'replace') or '/'}: "
                    f"{names[new_name].decode('utf-8', 'replace')!r} and {entry.name.decode('utf-8', 'replace')!r} "
                    f"both become {new_name.decode('utf-8', 'replace')!r}"
                )
            # end if
            names[new_name] = entry.name
            entries.append(TreeEntry(mode=entry.mode, name=new_name, sha=new_sha))
        # end for
        new = self.writer.write(kind, format_tree(entries))
        self.tree_map[key] = new
        return new
    # end def

    def rewrite_commit(self, sha: str) -> str:
        kind, data = self.reader.read(sha)
        headers, message = split_object(data)
        new_headers: list[tuple[bytes, bytes]] = []
        changed = False
        for key, value in headers:
            new_value = value
            if key == b"tree":
                new_value = self.rewrite_tree(value.decode("ascii")).encode("ascii")
            elif key == b"parent":
                parent = value.decode("ascii")
                if parent not in self.commit_map:
                    raise KeyError(f"parent {parent} of {sha} is not rewritten yet")
                # end if
                new_value = self.commit_map[parent].encode("ascii")
            elif key in {b"author", b"committer"}:
                new_value = self.identities.apply(value)
            # end if
            changed = changed or new_value != value
            new_headers.append((key, new_value))
        # end for
        new_message = self.rules.apply(message)
        changed = changed or new_message != message
        if not changed:
            new = self.writer.write(kind, data)
        else:
            # The old signatures no longer match, so they go.
            kept = [(key, value) for key, value in new_headers if key not in SIGNATURE_HEADERS]
            new = self.writer.write(kind, join_object(kept, new_message))
        # end if
        self.commit_map[sha] = new
        return new
    # end def

    def rewrite_tag(self, sha: str) -> str:
        """Rewrite an annotated tag; its target must already be rewritten (commits) or is rewritten here (trees, blobs, tags)."""
        if sha in self.tag_map:
            return self.tag_map[sha]
        # end if
        kind, data = self.reader.read(sha)
        headers, message = split_object(data)
        target_type = dict(headers).get(b"type", b"")
        new_headers: list[tuple[bytes, bytes]] = []
        for key, value in headers:
            if key == b"object":
                target = value.decode("ascii")
                match target_type:
                    case b"commit":
                        new_target = self.commit_map[target]
                    case b"tag":
                        new_target = self.rewrite_tag(target)
                    case b"tree":
                        new_target = self.rewrite_tree(target)
                    case _:
                        new_target = self.rewrite_blob(target, symlink=False)
                # end match
                value = new_target.encode("ascii")
            elif key == b"tag":
                value = self.rules.apply(value)
            elif key == b"tagger":
                value = self.identities.apply(value)
            # end if
            new_headers.append((key, value))
        # end for
        new_message = self.rules.apply(message)
        if new_headers == headers and new_message == message:
            new = self.writer.write(kind, data)
        else:
            new = self.writer.write(kind, join_object(new_headers, TAG_SIGNATURE_RE.sub(b"", new_message)))
        # end if
        self.tag_map[sha] = new
        return new
    # end def
# end class


def build_identity_mapper(config: RebrandConfig) -> IdentityMapper:
    return IdentityMapper(old=config.old_identity, new=config.new_identity, owner_re=re.compile(whole_word(config.old_owner)))
# end def
