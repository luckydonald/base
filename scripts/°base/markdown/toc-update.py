#!/usr/bin/env python3
"""Write or update the table of contents of Markdown files. Usage: `scripts/toc_update.py [--check] FILE…`"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

main = importlib.import_module("°toc_lib.cli").main

if __name__ == "__main__":
    raise SystemExit(main())
