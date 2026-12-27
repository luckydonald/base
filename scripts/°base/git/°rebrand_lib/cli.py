"""Command line of `rebrand-fork.py`."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .config import VARIABLES, ConfigError, load_config, process_env
from .sync import RebrandError, RunOptions, run

DESCRIPTION: str = """\
Rewrite an upstream repository into a rebranded fork: identities, commit messages, file contents, paths and ref names.
Without options it fetches the upstream and replays only the commits that are not mapped yet (the first run starts at the root).
All settings come from REBRAND_* variables, the process env overriding the env file.
"""


def build_parser() -> argparse.ArgumentParser:
    variables = "\n".join(f"  {name:<30} {description}" for name, description in VARIABLES.items())
    ap = argparse.ArgumentParser(
        description=DESCRIPTION,
        epilog=f"environment:\n{variables}",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--env-file", type=Path, help="env file with the REBRAND_* settings (default: $REBRAND_ENV_FILE)")
    ap.add_argument("--full", action="store_true", help="ignore the stored mapping and rewrite everything from the root")
    ap.add_argument("--verify", action="store_true", help="rebuild from the root and compare with the stored mapping, changing no refs")
    ap.add_argument("--dry-run", action="store_true", help="rewrite objects, but only print the ref updates")
    ap.add_argument("--no-fetch", dest="fetch", action="store_false", help="use the upstream mirror as it is")
    ap.add_argument("--force", action="store_true", help="also move branches that the new tip does not contain")
    ap.add_argument("--push", action=argparse.BooleanOptionalAction, default=None, help="push to origin (default: $REBRAND_PUSH)")
    return ap
# end def


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        config = load_config(process_env(), args.env_file.expanduser() if args.env_file else None)
        options = RunOptions(full=args.full, verify=args.verify, dry_run=args.dry_run, fetch=args.fetch, push=args.push, force=args.force)
        result = run(config, options)
    except (ConfigError, RebrandError, ValueError, KeyError) as error:
        print(f"rebrand-fork: {error}", file=sys.stderr)
        return 2
    # end try
    if args.verify:
        for old, stored, rebuilt in result.mismatches:
            print(f"mismatch {old}: stored {stored or '-'}, rebuilt {rebuilt or '-'}")
        # end for
        print(f"Verified: {len(result.mismatches)} mismatches.")
        return 1 if result.mismatches else 0
    # end if
    for ref, old, new in result.updates:
        print(f"{'would move' if args.dry_run else 'moved'} {ref}: {old[:12]} -> {new[:12]}")
    # end for
    if result.skipped:
        print(f"Rewrote {result.rewritten} commits, moved {len(result.updates)} refs, left {len(result.skipped)} refs as they are.")
    elif result.noop:
        print("Up to date, nothing to do.")
    else:
        print(f"Rewrote {result.rewritten} commits, moved {len(result.updates)} refs.")
    # end if
    return 1 if result.skipped else 0
# end def
