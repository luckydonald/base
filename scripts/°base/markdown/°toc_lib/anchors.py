"""GitHub's anchor names for headlines."""
from __future__ import annotations

import unicodedata

# Symbols which Unicode counts as alphabetic, so GitHub keeps them: circled, squared and negative Latin letters.
ALPHABETIC_SYMBOLS = ((0x24B6, 0x24E9), (0x1F130, 0x1F149), (0x1F150, 0x1F169), (0x1F170, 0x1F189))


def is_kept(character: str) -> bool:
    if character in "- ":
        return True
    category = unicodedata.category(character)
    if category[0] in "LM" or category in {"Nd", "Nl", "Pc"}:
        return True
    return any(first <= ord(character) <= last for first, last in ALPHABETIC_SYMBOLS)


def slug(plain: str) -> str:
    return "".join(character for character in plain.lower() if is_kept(character)).replace(" ", "-")


class AnchorNames:
    """Hands out the anchors of one document in order, numbering the duplicates like GitHub does."""

    def __init__(self) -> None:
        self.used: dict[str, int] = {}

    def add(self, plain: str) -> str:
        base = slug(plain)
        name = base
        while name in self.used:
            self.used[base] += 1
            name = f"{base}-{self.used[base]}"
        self.used[name] = 0
        return name
