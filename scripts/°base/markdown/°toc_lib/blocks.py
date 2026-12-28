"""Find the headlines and the ToC markers of a Markdown document.

This is a line scanner for the parts of GitHub Flavored Markdown which decide whether a line is a headline:
fenced code, HTML blocks and comments, block quotes, list items, front matter and underlined (setext) headlines.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

START_MARKER = "<!-- ToC -->"
END_MARKER = "<!-- end ToC -->"

QUOTE_RE = re.compile(r" {0,3}> ?")
LIST_ITEM_RE = re.compile(r" {0,3}(?:[-+*]|\d{1,9}[.)])(?: {1,4}|\t)(?=\S)")
FENCE_RE = re.compile(r" {0,3}(`{3,}(?=[^`]*$)|~{3,})")
ATX_RE = re.compile(r" {0,3}(#{1,6})(?:[ \t]+(.*))?$")
CLOSING_HASHES_RE = re.compile(r"(?:^|[ \t]+)#+$")
SETEXT_RE = re.compile(r" {0,3}(=+|-+)[ \t]*$")
THEMATIC_BREAK_RE = re.compile(r" {0,3}([-*_])[ \t]*(?:\1[ \t]*){2,}$")
REFERENCE_RE = re.compile(r" {0,3}\[((?:[^\[\]\\]|\\.)+)\]:")
FRONT_MATTER_KEY_RE = re.compile(r"[\w\"'-]+[ \t]*:|#")
HTML_HEADLINE_RE = re.compile(r"<h([1-6])\b[^>]*>(.*?)</h\1>", re.IGNORECASE)
RAW_HTML_RE = re.compile(r" {0,3}<(pre|script|style|textarea)(?=[\s>]|$)", re.IGNORECASE)
BLOCK_HTML_RE = re.compile(
    r" {0,3}</?(?:address|article|aside|blockquote|body|br|center|col|colgroup|dd|details|dialog|div|dl|dt|fieldset|figcaption"
    r"|figure|footer|form|h[1-6]|head|header|hr|html|iframe|legend|li|link|main|menu|nav|ol|optgroup|option|p|param|section"
    r"|source|summary|table|tbody|td|tfoot|th|thead|title|tr|track|ul)(?=[\s/>]|$)",
    re.IGNORECASE,
)
UNTIL_BLANK_LINE = ""


@dataclass
class Headline:
    level: int
    title: str
    first_line: int
    last_line: int
    # Headlines in quotes, list items and raw HTML get an anchor (so they count for duplicates), but no ToC entry.
    listed: bool


@dataclass
class Document:
    headlines: list[Headline] = field(default_factory=list)
    references: set[str] = field(default_factory=set)
    start_markers: list[int] = field(default_factory=list)
    end_markers: list[int] = field(default_factory=list)


@dataclass
class Fence:
    characters: str
    quote_depth: int
    indent: int

    def is_closed_by(self, content: str) -> bool:
        stripped = content.strip(" \t")
        return len(stripped) >= len(self.characters) and not stripped.strip(self.characters[0])


@dataclass
class Paragraph:
    first_line: int
    quote_depth: int
    in_list: bool
    lines: list[str]


def normalize_reference(label: str) -> str:
    return " ".join(label.split()).casefold()


def strip_quotes(line: str, limit: Optional[int] = None) -> tuple[int, str]:
    """Remove up to `limit` levels of `>`, and return how many there were."""
    depth = 0
    while limit is None or depth < limit:
        match = QUOTE_RE.match(line)
        if match is None:
            break
        depth += 1
        line = line[match.end():]
    return depth, line


def front_matter_end(lines: list[str]) -> int:
    """Index of the first line after the YAML front matter, 0 without one."""
    if len(lines) < 2 or lines[0].rstrip() != "---" or not FRONT_MATTER_KEY_RE.match(lines[1]):
        return 0
    for index in range(1, len(lines)):
        if lines[index].rstrip() in {"---", "..."}:
            return index + 1
    return 0


def scan(lines: list[str]) -> Document:
    """Parse lines without their line feed. A trailing carriage return is fine."""
    document = Document()
    fence: Optional[Fence] = None
    html_end: Optional[str] = None
    paragraph: Optional[Paragraph] = None

    for index in range(front_matter_end(lines), len(lines)):
        line = lines[index].rstrip("\r")

        if fence is not None:
            depth, content = strip_quotes(line, fence.quote_depth)
            indent = len(content) - len(content.lstrip(" \t"))
            left_container = depth < fence.quote_depth or (bool(content.strip()) and indent < fence.indent)
            if not left_container:
                if fence.is_closed_by(content):
                    fence = None
                continue
            fence = None

        depth, content = strip_quotes(line)

        if html_end is not None:
            add_html_headlines(document, content, index)
            if html_end == UNTIL_BLANK_LINE:
                html_end = html_end if content.strip() else None
            elif html_end in content.lower():
                html_end = None
            continue

        if not content.strip():
            paragraph = None
            continue

        if paragraph is not None and paragraph.quote_depth != depth:
            paragraph = None
        underline = SETEXT_RE.match(content)
        if paragraph is not None and not paragraph.in_list and underline is not None:
            document.headlines.append(Headline(
                level=1 if underline.group(1)[0] == "=" else 2, title="\n".join(paragraph.lines),
                first_line=paragraph.first_line, last_line=index, listed=depth == 0,
            ))
            paragraph = None
            continue
        if THEMATIC_BREAK_RE.match(content):
            paragraph = None
            continue

        list_indent = 0
        item = LIST_ITEM_RE.match(content)
        while item is not None:
            list_indent += item.end()
            content = content[item.end():]
            paragraph = None
            item = LIST_ITEM_RE.match(content)
        nested = depth > 0 or list_indent > 0

        opening = FENCE_RE.match(content)
        if opening is not None:
            fence = Fence(opening.group(1), depth, list_indent)
            paragraph = None
            continue

        atx = ATX_RE.match(content)
        if atx is not None:
            title = CLOSING_HASHES_RE.sub("", (atx.group(2) or "").strip(" \t"))
            document.headlines.append(Headline(len(atx.group(1)), title, index, index, listed=not nested))
            paragraph = None
            continue

        raw_html = RAW_HTML_RE.match(content)
        if content.lstrip(" ").startswith("<!--") and not content.startswith("    "):
            if not nested and content.strip() == START_MARKER:
                document.start_markers.append(index)
            elif not nested and content.strip() == END_MARKER:
                document.end_markers.append(index)
            elif "-->" not in content:
                html_end = "-->"
            paragraph = None
            continue
        if raw_html is not None:
            closing = f"</{raw_html.group(1).lower()}>"
            html_end = None if closing in content.lower() else closing
            paragraph = None
            continue
        if BLOCK_HTML_RE.match(content):
            add_html_headlines(document, content, index)
            html_end = UNTIL_BLANK_LINE
            paragraph = None
            continue

        if paragraph is None:
            reference = REFERENCE_RE.match(content)
            if reference is not None:
                document.references.add(normalize_reference(reference.group(1)))
                continue
            if content.startswith(("    ", "\t")):
                continue  # indented code
            paragraph = Paragraph(index, depth, list_indent > 0, [])
        paragraph.lines.append(content.strip())

    return document


def add_html_headlines(document: Document, content: str, index: int) -> None:
    for match in HTML_HEADLINE_RE.finditer(content):
        document.headlines.append(Headline(int(match.group(1)), match.group(2), index, index, listed=False))
