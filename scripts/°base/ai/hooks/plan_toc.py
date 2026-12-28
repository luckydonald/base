"""Table of contents of the saved plans, for the hooks which write and read them.

The library is imported on use, and every failure is caught, so that even a broken or missing one can't stop a hook.
"""
from __future__ import annotations

import sys
from importlib import import_module
from pathlib import Path
from types import ModuleType

LIBRARY_DIR = Path(__file__).resolve().parents[2] / "markdown"


def load_library() -> ModuleType:
    if str(LIBRARY_DIR) not in sys.path:
        sys.path.insert(0, str(LIBRARY_DIR))
    return import_module("°toc_lib")


def with_toc(text: str) -> str:
    """The plan with a new or updated table of contents, or unchanged if that fails for any reason."""
    try:
        return load_library().update_toc(text)
    except Exception as error:
        print(f"saving the plan without updating its table of contents: {error!r}", file=sys.stderr)
        return text


def split_at_toc(text: str) -> tuple[str, str]:
    """The plan's text before and after its table of contents, or all of it and nothing if there is none."""
    try:
        return load_library().split_toc(text) or (text, "")
    except Exception as error:
        print(f"reading the plan with its table of contents: {error!r}", file=sys.stderr)
        return text, ""
