"""A small `.env` parser: `KEY=value`, optional `export`, `#` comments, and quoted values which may span lines."""
from __future__ import annotations

import re
from pathlib import Path

LINE_RE: re.Pattern[str] = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$")
ESCAPES: dict[str, str] = {"n": "\n", "t": "\t", '"': '"', "\\": "\\", "$": "$"}


def unescape_double_quoted(raw: str) -> str:
    out: list[str] = []
    index = 0
    while index < len(raw):
        char = raw[index]
        if char == "\\" and index + 1 < len(raw) and raw[index + 1] in ESCAPES:
            out.append(ESCAPES[raw[index + 1]])
            index += 2
            continue
        # end if
        out.append(char)
        index += 1
    # end while
    return "".join(out)
# end def


def find_closing_quote(text: str, start: int, quote: str) -> int:
    """Return the index of the closing `quote` at or after `start`, honoring backslash escapes in double quotes, or -1."""
    index = start
    while index < len(text):
        char = text[index]
        if quote == '"' and char == "\\":
            index += 2
            continue
        # end if
        if char == quote:
            return index
        # end if
        index += 1
    # end while
    return -1
# end def


def parse_env_text(text: str) -> dict[str, str]:
    """Parse `.env`-shaped text; later keys win, like a shell sourcing the file."""
    values: dict[str, str] = {}
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        # end if
        match = LINE_RE.match(line)
        if match is None:
            raise ValueError(f"env file line {index}: expected KEY=value")
        # end if
        key, rest = match.group(1), match.group(2)
        if rest[:1] in {'"', "'"}:
            quote = rest[0]
            body = rest[1:]
            end = find_closing_quote(body, 0, quote)
            while end < 0:
                if index >= len(lines):
                    raise ValueError(f"env file: unterminated quote for {key}")
                # end if
                body += "\n" + lines[index]
                index += 1
                end = find_closing_quote(body, 0, quote)
            # end while
            value = body[:end]
            values[key] = unescape_double_quoted(value) if quote == '"' else value
        else:
            values[key] = re.sub(r"\s+#.*$", "", rest).strip()
        # end if
    # end while
    return values
# end def


def load_env_file(path: Path) -> dict[str, str]:
    return parse_env_text(path.read_text(encoding="utf-8"))
# end def
