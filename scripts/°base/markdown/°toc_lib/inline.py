"""Turn the raw Markdown of a headline into a ToC link label and into its rendered text."""
from __future__ import annotations

import html
import re
from collections.abc import Set
from typing import Optional

from .blocks import normalize_reference

PUNCTUATION = frozenset("!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~")
BACKTICKS_RE = re.compile(r"`+")
UNDERSCORES_RE = re.compile(r"_+")
ENTITY_RE = re.compile(r"&(?:#\d{1,7}|#[xX][0-9a-fA-F]{1,6}|[A-Za-z][A-Za-z0-9]*);")
AUTOLINK_RE = re.compile(r"<([A-Za-z][A-Za-z0-9+.-]{1,31}:[^\s<>]*|[^\s<>@]+@[^\s<>]+)>")
HTML_TAG_RE = re.compile(r"<!--.*?-->|</?([A-Za-z][A-Za-z0-9-]*)(?:\s[^<>]*)?/?>", re.DOTALL)
LINK_TARGET_RE = re.compile(
    r"\(\s*(?:<[^<>\n]*>|[^\s()]*(?:\([^\s()]*\)[^\s()]*)*)(?:\s+(?:\"[^\"]*\"|'[^']*'|\([^()]*\)))?\s*\)"
)


def code_span_end(text: str, start: int) -> Optional[int]:
    """End of the code span which opens at `start`, `None` if those backticks are never closed."""
    opening = BACKTICKS_RE.match(text, start)
    if opening is None:
        return None
    for closing in BACKTICKS_RE.finditer(text, opening.end()):
        if len(closing.group()) == len(opening.group()):
            return closing.end()
    return None


def skip_atom(text: str, index: int) -> int:
    """Next index, where an escape and a code span count as one character."""
    if text[index] == "\\":
        return index + 2
    if text[index] == "`":
        end = code_span_end(text, index)
        return end if end is not None else index + len(BACKTICKS_RE.match(text, index).group())
    return index + 1


def closing_bracket(text: str, start: int) -> Optional[int]:
    depth = 0
    index = start
    while index < len(text):
        if text[index] == "[":
            depth += 1
        elif text[index] == "]":
            depth -= 1
            if depth == 0:
                return index
        index = skip_atom(text, index)
    return None


def closing_underscores(text: str, start: int, length: int) -> Optional[int]:
    index = start
    while index < len(text):
        if text[index] != "_":
            index = skip_atom(text, index)
            continue
        run = UNDERSCORES_RE.match(text, index).group()
        after = text[index + len(run):index + len(run) + 1]
        if len(run) == length and index > start and not text[index - 1].isspace() and not after.isalnum():
            return index
        index += len(run)
    return None


def link_end(text: str, closing: int, inner: str, references: Set[str]) -> Optional[int]:
    """End of the link whose text ends at `closing`, `None` if the brackets are not a link."""
    target = LINK_TARGET_RE.match(text, closing + 1)
    if target is not None:
        return target.end()
    if text[closing + 1:closing + 2] == "[":
        label_end = closing_bracket(text, closing + 1)
        if label_end is not None:
            label = text[closing + 2:label_end] or inner
            if normalize_reference(label) in references:
                return label_end + 1
    if normalize_reference(inner) in references:
        return closing + 1
    return None


def render_inline(text: str, references: Set[str] = frozenset()) -> tuple[str, str]:
    """Return the label (Markdown which is safe inside `[…]`) and the plain text GitHub builds the anchor from.

    Links become their text, since links can't be nested. Images are dropped.
    A footnote counts with its own name, GitHub uses its number instead.
    """
    label: list[str] = []
    plain: list[str] = []
    index = 0
    while index < len(text):
        character = text[index]

        if character == "\\" and text[index + 1:index + 2] in PUNCTUATION:
            label.append(text[index:index + 2])
            plain.append(text[index + 1])
            index += 2
            continue

        if character == "`":
            end = skip_atom(text, index)
            span = text[index:end]
            label.append(span)
            if code_span_end(text, index) is not None:
                ticks = len(BACKTICKS_RE.match(span).group())
                span = span[ticks:-ticks]
                if span.strip(" ") and span[0] == span[-1] == " ":
                    span = span[1:-1]
            plain.append(span)
            index = end
            continue

        is_image = text.startswith("![", index)
        if character == "[" or is_image:
            opening = index + is_image
            closing = closing_bracket(text, opening)
            if closing is not None:
                inner = text[opening + 1:closing]
                end = link_end(text, closing, inner, references)
                if end is not None:
                    if inner.startswith("^") and not is_image:
                        plain.append(inner[1:])
                    elif not is_image:
                        inner_label, inner_plain = render_inline(inner, references)
                        label.append(inner_label)
                        plain.append(inner_plain)
                    index = end
                    continue

        if character == "<":
            autolink = AUTOLINK_RE.match(text, index)
            if autolink is not None:
                label.append(autolink.group(1))
                plain.append(autolink.group(1))
                index = autolink.end()
                continue
            tag = HTML_TAG_RE.match(text, index)
            if tag is not None:
                if (tag.group(1) or "a").lower() not in {"a", "img"}:
                    label.append(tag.group())
                index = tag.end()
                continue

        if character == "&":
            entity = ENTITY_RE.match(text, index)
            if entity is not None:
                label.append(entity.group())
                plain.append(html.unescape(entity.group()))
                index = entity.end()
                continue

        if character == "_":
            run = UNDERSCORES_RE.match(text, index).group()
            inner_start = index + len(run)
            can_open = not text[index - 1:index].isalnum() and not text[inner_start:inner_start + 1].isspace()
            closing = closing_underscores(text, inner_start, len(run)) if can_open else None
            if closing is not None:
                inner_label, inner_plain = render_inline(text[inner_start:closing], references)
                label.append(run + inner_label + run)
                plain.append(inner_plain)
                index = closing + len(run)
            else:
                label.append(run)
                plain.append(run)
                index = inner_start
            continue

        label.append("\\" + character if character in "[]" else " " if character == "\n" else character)
        plain.append(character)
        index += 1
    return "".join(label).strip(), "".join(plain)
