"""Text replacement rules, applied to file contents, paths, commit messages and ref names alike.

All rules run in one left-to-right pass, so a replacement's output is never matched again.
At one position the first rule in this order wins:

1. the extra literal replacements (`REBRAND_REPLACE`), longest first,
2. the old identity's email and name (`REBRAND_REPLACE_IDENTITY_TEXT`),
3. the owner, then the repository name, both as whole words in every case variant.

A whole word is not touched by an ASCII letter or digit on either side, so `rebase`, `database`, `base64` and `baseline` stay.
`-`, `_`, `.`, `/`, `°` and the like are separators, so `install-base`, `°base` and `base_branch` are rewritten.
An escape directly in front (`%B0`, `\\302`, `\\xb0`, `\\u00b0`, `\\t`) counts as a separator too, for encoded `°` paths and the like.
A match next to `_`, or one in upper case, uses an identifier-safe replacement (`-` becomes `_`), so `X_OLD` stays a valid name.
A match that overlaps any `REBRAND_EXCLUDE` regex match is left alone.

Columns stay aligned: when a line's replacements change its length, the next gap of two or more spaces on that line (not a trailing one) grows or shrinks by the difference, so box drawings, padded tables and aligned comments keep their shape.
A gap only shrinks down to one space, and a two-space gap never shrinks.
"""
from __future__ import annotations

import bisect
import re
from dataclasses import dataclass, field

from .config import RebrandConfig

LEFT_BOUNDARY: bytes = (
    rb"(?:(?<![A-Za-z0-9])|(?<=%[0-9A-Fa-f]{2})|(?<=\\[0-7]{3})|(?<=\\x[0-9A-Fa-f]{2})|(?<=\\u[0-9A-Fa-f]{4})"
    rb"|(?<=\\[abfnrtv]))"
)
# A newline, or a run of two or more spaces: the gaps that align columns.
GAP_RE: re.Pattern[bytes] = re.compile(rb"\n| {2,}")
RIGHT_BOUNDARY: bytes = rb"(?![A-Za-z0-9])"
IDENTIFIER_UNSAFE_RE: re.Pattern[str] = re.compile(r"[^A-Za-z0-9_]")


def whole_word(word: str) -> bytes:
    return LEFT_BOUNDARY + b"(?i:" + re.escape(word.encode("utf-8")) + b")" + RIGHT_BOUNDARY
# end def


def match_case(found: bytes, new: str) -> str:
    """Carry the case style of `found` (lower, Title, UPPER) over to `new`."""
    text = found.decode("utf-8", "surrogateescape")
    if text.isupper():
        return new.upper()
    # end if
    if text[:1].isupper():
        return new[:1].upper() + new[1:]
    # end if
    return new
# end def


@dataclass(frozen=True)
class Rule:
    """One alternative of the combined pattern."""

    pattern: bytes
    new: str
    word: bool  # a whole-word rule: apply case style and identifier-safe form
# end class


@dataclass
class TextRules:
    rules: tuple[Rule, ...]
    excludes: tuple[re.Pattern[bytes], ...]
    combined: re.Pattern[bytes] = field(init=False)

    def __post_init__(self) -> None:
        self.combined = re.compile(b"|".join(b"(" + rule.pattern + b")" for rule in self.rules))
    # end def

    def protected_spans(self, data: bytes) -> tuple[list[int], list[int]]:
        spans = sorted(match.span() for exclude in self.excludes for match in exclude.finditer(data) if match.end() > match.start())
        return [span[0] for span in spans], [span[1] for span in spans]
    # end def

    def replacement(self, match: re.Match[bytes], data: bytes) -> bytes:
        rule = self.rules[(match.lastindex or 1) - 1]
        if not rule.word:
            return rule.new.encode("utf-8")
        # end if
        found = match.group(0)
        before = data[match.start() - 1 : match.start()] if match.start() else b""
        after = data[match.end() : match.end() + 1]
        new = rule.new
        if b"_" in (before, after) or found.decode("utf-8", "surrogateescape").isupper():
            new = IDENTIFIER_UNSAFE_RE.sub("_", new)
        # end if
        return match_case(found, new).encode("utf-8")
    # end def

    def apply(self, data: bytes) -> bytes:
        if not self.rules or self.combined.search(data) is None:
            return data
        # end if
        starts, ends = self.protected_spans(data) if self.excludes else ([], [])
        edits: list[tuple[int, int, bytes]] = []
        for match in self.combined.finditer(data):
            # Any exclusion span with span_start < match end and span_end > match start overlaps.
            index = bisect.bisect_left(starts, match.end())
            if any(ends[i] > match.start() for i in range(index)):
                continue
            # end if
            new = self.replacement(match, data)
            if new != match.group(0):
                edits.append((match.start(), match.end(), new))
            # end if
        # end for
        return join_aligned(data, edits) if edits else data
    # end def
# end class


def build_rules(config: RebrandConfig) -> TextRules:
    rules: list[Rule] = []
    for old, new in sorted(config.replacements, key=lambda pair: -len(pair[0])):
        rules.append(Rule(pattern=re.escape(old.encode("utf-8")), new=new, word=False))
    # end for
    if config.replace_identity_text:
        if config.old_identity.email and config.old_identity.email != config.new_identity.email:
            rules.append(Rule(pattern=b"(?i:" + re.escape(config.old_identity.email.encode("utf-8")) + b")", new=config.new_identity.email, word=False))
        # end if
        if config.old_identity.name and config.old_identity.name != config.new_identity.name:
            pattern = LEFT_BOUNDARY + re.escape(config.old_identity.name.encode("utf-8")) + RIGHT_BOUNDARY
            rules.append(Rule(pattern=pattern, new=config.new_identity.name, word=False))
        # end if
    # end if
    rules.append(Rule(pattern=whole_word(config.old_owner), new=config.new_owner, word=True))
    rules.append(Rule(pattern=whole_word(config.old_name), new=config.new_name, word=True))
    excludes = tuple(re.compile(pattern.encode("utf-8")) for pattern in config.excludes)
    return TextRules(rules=tuple(rules), excludes=excludes)
# end def


def char_length(data: bytes) -> int:
    return len(data.decode("utf-8", "surrogateescape"))
# end def


def adjust_gaps(segment: bytes, pending: int, at_end: bool) -> tuple[bytes, int]:
    """Absorb the pending length change of the current line in the segment's first suitable space gap."""
    out: list[bytes] = []
    index = 0
    for gap in GAP_RE.finditer(segment):
        out.append(segment[index : gap.start()])
        token = gap.group(0)
        if token == b"\n":
            pending = 0
        elif pending:
            following = segment[gap.end() : gap.end() + 1]
            trailing = following in {b"\r", b"\n"} or (not following and at_end)
            width = len(token)
            if trailing:
                pass
            elif pending < 0:
                token = b" " * (width - pending)
                pending = 0
            elif width >= 3:
                absorbed = min(pending, width - 1)
                token = b" " * (width - absorbed)
                pending -= absorbed
            # end if
        # end if
        out.append(token)
        index = gap.end()
    # end for
    out.append(segment[index:])
    return b"".join(out), pending
# end def


def join_aligned(data: bytes, edits: list[tuple[int, int, bytes]]) -> bytes:
    out: list[bytes] = []
    position = 0
    pending = 0  # how many characters the current line grew so far, not yet absorbed by a gap
    for start, end, new in edits:
        segment, pending = adjust_gaps(data[position:start], pending, at_end=False)
        out += [segment, new]
        pending += char_length(new) - char_length(data[start:end])
        position = end
    # end for
    segment, pending = adjust_gaps(data[position:], pending, at_end=True)
    out.append(segment)
    return b"".join(out)
# end def
