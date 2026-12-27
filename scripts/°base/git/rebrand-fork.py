#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
"""Rewrite an upstream repository into a rebranded fork, and keep it updated with later upstream commits.

Usage:
    scripts/°base/git/rebrand-fork.py --env-file path/to/fork.rebrand.env           # first run: from the root
    scripts/°base/git/rebrand-fork.py --env-file path/to/fork.rebrand.env           # later: only new commits
    scripts/°base/git/rebrand-fork.py --env-file path/to/fork.rebrand.env --verify  # rebuild and compare

The settings are `REBRAND_*` variables (see `--help` and `rebrand-fork.example.env`); the implementation is `°rebrand_lib`.
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

main = importlib.import_module("°rebrand_lib.cli").main

if __name__ == "__main__":
    raise SystemExit(main())
