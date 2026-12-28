"""Insert or replace the ToC of a Markdown text."""
from __future__ import annotations

from .anchors import AnchorNames
from .blocks import END_MARKER, START_MARKER, Document, scan
from .inline import render_inline

TOC_TITLE = "Table of Content"
TOC_HEADLINE = f"###### {TOC_TITLE}"
KNOWN_TITLES = frozenset({"table of content", "table of contents"})
BYTE_ORDER_MARK = "\ufeff"


class TocError(ValueError):
    """The ToC markers of the document don't form exactly one start and end pair."""


def toc_entries(document: Document) -> list[str]:
    """One nested list item per headline. The depth follows the parent headlines, so skipped levels don't indent."""
    anchors = AnchorNames()
    parents: list[int] = []
    entries: list[str] = []
    for headline in document.headlines:
        label, plain = render_inline(headline.title, document.references)
        if not plain:
            continue  # GitHub gives an empty headline no anchor
        anchor = anchors.add(plain)
        if not headline.listed:
            continue
        while parents and parents[-1] >= headline.level:
            parents.pop()
        entries.append(f"{'  ' * len(parents)}- [{label or anchor}](#{anchor})")
        parents.append(headline.level)
    return entries


def existing_toc(document: Document, lines: list[str]) -> tuple[int, int] | None:
    """Line range of the present ToC including its headline, `None` if there is none."""
    starts, ends = document.start_markers, document.end_markers
    if not starts and not ends:
        return None
    if len(starts) != 1 or len(ends) != 1 or starts[0] > ends[0]:
        found = ", ".join(
            [f"`{START_MARKER}` in line {index + 1}" for index in starts]
            + [f"`{END_MARKER}` in line {index + 1}" for index in ends]
        )
        raise TocError(f"expected one `{START_MARKER}` followed by one `{END_MARKER}`, found {found}")
    first = starts[0]
    above = first - 1
    while above >= 0 and not lines[above].strip():
        above -= 1
    for headline in document.headlines:
        if headline.listed and headline.last_line == above and headline.title.strip().lower() in KNOWN_TITLES:
            first = headline.first_line
    return first, ends[0] + 1


def split_toc(text: str) -> tuple[str, str] | None:
    """The text before and after the ToC, `None` if there is none. The blank lines around the ToC are kept."""
    lines = text.split("\n")
    present = existing_toc(scan(lines), lines)
    if present is None:
        return None
    first, end = present
    return "\n".join(lines[:first]), "\n".join(lines[end:])


def update_toc(text: str) -> str:
    """Return the text with an up to date ToC.

    A present ToC is replaced where it is, a new one goes below the first headline.
    Text without any headline is returned unchanged.
    """
    mark = BYTE_ORDER_MARK if text.startswith(BYTE_ORDER_MARK) else ""
    lines = text[len(mark):].split("\n")
    carriage_return = "\r" if "\r\n" in text else ""
    document = scan(lines)

    present = existing_toc(document, lines)
    if present is not None:
        first, end = present
    else:
        top = next((headline for headline in document.headlines if headline.listed), None)
        if top is None:
            return text
        first = end = top.last_line + 1

    before, after = lines[:first], lines[end:]
    if before and end == len(lines) and first == end and carriage_return:
        before[-1] = before[-1].rstrip("\r") + "\r"  # the headline was the last line and had no line end
    head = ([""] if before and before[-1].strip() else []) + [TOC_HEADLINE, START_MARKER, ""]
    tail = ["", END_MARKER] + ([""] if after and after[0].strip() else [])

    # The ToC's own headline is already in place when the entries are collected, so a second run finds nothing new.
    entries = toc_entries(scan(before + head + tail + after))
    block = [line + carriage_return for line in head + entries + tail]
    if not after:
        block[-1] = block[-1].rstrip("\r")
    return mark + "\n".join(before + block + after)
