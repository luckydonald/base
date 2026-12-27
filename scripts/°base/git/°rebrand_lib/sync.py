"""One run: fetch the upstream mirror, rewrite the commits not mapped yet, move the fork's refs, save the state."""
from __future__ import annotations

import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .config import RebrandConfig
from .fork_commits import find_fork_commits, replay
from .objects import ObjectReader, ObjectWriter, git
from .rewrite import Rewriter, build_identity_mapper
from .rules import TextRules, build_rules
from .state import STATE_REF, State, load_state, write_state_commit

ZERO_SHA: str = "0" * 40
MANAGED_PREFIXES: tuple[str, ...] = ("refs/heads/", "refs/tags/")


class RebrandError(RuntimeError):
    pass
# end class


@dataclass(frozen=True)
class RunOptions:
    full: bool = False
    verify: bool = False
    dry_run: bool = False
    fetch: bool = True
    push: bool | None = None
    force: bool = False
# end class


@dataclass
class RunResult:
    rewritten: int = 0
    updates: list[tuple[str, str, str]] = field(default_factory=list)  # (ref, old, new); ZERO_SHA for none
    skipped: list[str] = field(default_factory=list)
    mismatches: list[tuple[str, str, str]] = field(default_factory=list)  # (upstream, stored, rebuilt)
    state_written: bool = False

    @property
    def noop(self) -> bool:
        return not self.rewritten and not self.updates and not self.state_written
    # end def
# end class


def run_git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True)
    if check and result.returncode != 0:
        raise RebrandError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    # end if
    return result
# end def


def ensure_target(target: Path) -> Path:
    """Create the fork's repository when missing; return its git dir."""
    # `.git` may already exist with only a runner clone inside (see `docs/README.md`).
    if not (target / ".git" / "HEAD").exists():
        target.mkdir(parents=True, exist_ok=True)
        run_git(target, "init", "--quiet")
    # end if
    return Path(run_git(target, "rev-parse", "--absolute-git-dir").stdout.strip())
# end def


def assert_outside_work_tree(script: Path, target: Path, git_dir: Path) -> None:
    """Refuse to run from a copy inside the fork's work tree, which a run may check out under the running script.

    Run from a throwaway clone instead, for example `<target>/.git/rebrand/runner` (see `docs/README.md`).
    """
    script, target, git_dir = script.resolve(), target.resolve(), git_dir.resolve()
    if script.is_relative_to(target) and not script.is_relative_to(git_dir):
        raise RebrandError(f"run this from a clone outside the fork's work tree, e.g. {git_dir / 'rebrand' / 'runner'}, not from {script}")
    # end if
# end def


def ensure_mirror(config: RebrandConfig, fetch: bool, log: Callable[[str], None]) -> str:
    """Create and fetch the bare upstream mirror; return the upstream default branch name."""
    mirror = config.upstream_dir
    if not (mirror / "HEAD").exists():
        mirror.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init", "--bare", "--quiet", str(mirror)], check=True)
        fetch = True
    # end if
    if fetch:
        log("Fetching the upstream …")
        git(mirror, "fetch", "--prune", "--no-tags", "--quiet", config.upstream_url, "+refs/heads/*:refs/heads/*", "+refs/tags/*:refs/tags/*")
        for line in git(mirror, "ls-remote", "--symref", config.upstream_url, "HEAD").splitlines():
            if line.startswith("ref: ") and line.endswith("\tHEAD"):
                git(mirror, "symbolic-ref", "HEAD", line[len("ref: ") : -len("\tHEAD")])
            # end if
        # end for
    # end if
    head = git(mirror, "symbolic-ref", "--quiet", "HEAD", check=False).strip()
    return head.removeprefix("refs/heads/")
# end def


def list_refs(git_dir: Path) -> dict[str, tuple[str, str]]:
    """`refname -> (sha, type)` for the branches and tags of a repository."""
    output = git(git_dir, "for-each-ref", "--format=%(objectname) %(objecttype) %(refname)", *MANAGED_PREFIXES)
    refs: dict[str, tuple[str, str]] = {}
    for line in output.splitlines():
        sha, kind, ref = line.split(" ", 2)
        refs[ref] = (sha, kind)
    # end for
    return refs
# end def


def map_ref_name(rules: TextRules, ref: str) -> str:
    for prefix in MANAGED_PREFIXES:
        if ref.startswith(prefix):
            return prefix + rules.apply(ref[len(prefix) :].encode("utf-8")).decode("utf-8")
        # end if
    # end for
    raise RebrandError(f"unexpected ref {ref}")
# end def


def desired_refs(rules: TextRules, rewriter: Rewriter, upstream: dict[str, tuple[str, str]]) -> dict[str, str]:
    desired: dict[str, str] = {}
    sources: dict[str, str] = {}
    for ref, (sha, kind) in sorted(upstream.items()):
        new_ref = map_ref_name(rules, ref)
        if new_ref in desired:
            raise RebrandError(f"ref collision: {sources[new_ref]} and {ref} both become {new_ref}")
        # end if
        match kind:
            case "commit":
                new_sha = rewriter.commit_map[sha]
            case "tag":
                new_sha = rewriter.rewrite_tag(sha)
            case "tree":
                new_sha = rewriter.rewrite_tree(sha)
            case _:
                new_sha = rewriter.rewrite_blob(sha, symlink=False)
        # end match
        desired[new_ref] = new_sha
        sources[new_ref] = ref
    # end for
    return desired
# end def


def is_ancestor(target: Path, older: str, newer: str) -> bool:
    return run_git(target, "merge-base", "--is-ancestor", older, newer, check=False).returncode == 0
# end def


def checked_out_ref(target: Path) -> str:
    if run_git(target, "rev-parse", "--is-bare-repository").stdout.strip() == "true":
        return ""
    # end if
    return run_git(target, "symbolic-ref", "--quiet", "HEAD", check=False).stdout.strip()
# end def


@dataclass
class Plan:
    updates: list[tuple[str, str, str]] = field(default_factory=list)  # (ref, old, new); ZERO_SHA for none
    # The rewritten upstream tip of every ref that is or will be in place. It is what the state records,
    # so a branch carrying fork-only commits never equals its record and is never deleted automatically.
    recorded: dict[str, str] = field(default_factory=dict)
# end class


def plan_updates(
    target: Path,
    git_dir: Path,
    target_reader: ObjectReader,
    writer: ObjectWriter,
    desired: dict[str, str],
    current: dict[str, str],
    recorded: dict[str, str],
    rewritten: set[str],
    force: bool,
    result: RunResult,
    log: Callable[[str], None],
) -> Plan:
    """Decide where every managed ref goes; fork-only commits on a branch are replayed onto its new rewritten tip."""
    plan = Plan()
    for ref, new in sorted(desired.items()):
        old = current.get(ref, "")
        if old == new:
            plan.recorded[ref] = new
            continue
        # end if
        if not old:
            plan.updates.append((ref, ZERO_SHA, new))
            plan.recorded[ref] = new
            continue
        # end if
        fork = find_fork_commits(git_dir, old, rewritten)
        if fork.merge:
            log(f"Skipping {ref}: its fork-only commit {fork.merge[:12]} is a merge, which cannot be replayed.")
            result.skipped.append(ref)
            continue
        # end if
        if not fork.base:
            if not force:
                log(f"Skipping {ref}: it is at {old[:12]}, which shares no rewritten commit (use --force to replace it).")
                result.skipped.append(ref)
                continue
            # end if
            plan.updates.append((ref, old, new))
            plan.recorded[ref] = new
            continue
        # end if
        if fork.base == new:
            plan.recorded[ref] = new
            continue
        # end if
        if not force and not is_ancestor(target, fork.base, new):
            log(f"Skipping {ref}: it builds on {fork.base[:12]}, which {new[:12]} does not contain (use --force to move it).")
            result.skipped.append(ref)
            continue
        # end if
        tip = replay(git_dir, target_reader, writer, fork.commits, new) if fork.commits else new
        if tip is None:
            log(f"Skipping {ref}: its fork-only commits do not apply cleanly onto {new[:12]}.")
            result.skipped.append(ref)
            continue
        # end if
        if fork.commits:
            log(f"Replaying {len(fork.commits)} fork-only commits of {ref} onto {new[:12]}.")
        # end if
        plan.updates.append((ref, old, tip))
        plan.recorded[ref] = new
    # end for
    for ref, sha in sorted(recorded.items()):
        if ref in desired or ref not in current:
            continue
        # end if
        if current[ref] == sha:
            plan.updates.append((ref, sha, ZERO_SHA))
        else:
            log(f"Keeping {ref}: it is gone upstream, but was moved locally.")
            result.skipped.append(ref)
        # end if
    # end for
    return plan
# end def


def move_checked_out(
    config: RebrandConfig, updates: list[tuple[str, str, str]], log: Callable[[str], None]
) -> tuple[list[tuple[str, str, str]], list[tuple[str, str, str]], list[str]]:
    """Move the checked-out branch with `git reset --keep`, which updates the work tree and keeps local changes.

    Returns the applied update (if any), the updates left for the ref transaction, and the refs that could not move.
    """
    head_ref = checked_out_ref(config.target)
    applied: list[tuple[str, str, str]] = []
    remaining: list[tuple[str, str, str]] = []
    failed: list[str] = []
    for ref, old, new in updates:
        if ref != head_ref or old == ZERO_SHA:
            remaining.append((ref, old, new))
            continue
        # end if
        if new == ZERO_SHA:
            log(f"Keeping {ref}: it is checked out.")
            failed.append(ref)
            continue
        # end if
        moved = run_git(config.target, "reset", "--quiet", "--keep", new, check=False)
        if moved.returncode != 0:
            log(f"Could not move the checked-out {ref}: {moved.stderr.strip()}")
            failed.append(ref)
            continue
        # end if
        applied.append((ref, old, new))
    # end for
    return applied, remaining, failed
# end def


def apply_transaction(
    config: RebrandConfig,
    git_dir: Path,
    updates: list[tuple[str, str, str]],
    state_commit: str,
    previous_state: str,
    log: Callable[[str], None],
) -> None:
    """Move the refs and the state ref in one transaction; an unborn checked-out branch then gets its work tree."""
    head_ref = checked_out_ref(config.target)
    lines = ["start"]
    for ref, old, new in updates:
        lines.append(f"delete {ref} {old}" if new == ZERO_SHA else f"update {ref} {new} {old}")
    # end for
    if state_commit:
        lines.append(f"update {STATE_REF} {state_commit} {previous_state or ZERO_SHA}")
    # end if
    lines += ["prepare", "commit"]
    result = subprocess.run(
        ["git", f"--git-dir={git_dir}", "update-ref", "--stdin"], input="\n".join(lines) + "\n", capture_output=True, text=True
    )
    if result.returncode != 0:
        raise RebrandError(f"ref update failed: {result.stderr.strip()}")
    # end if
    if head_ref and any(ref == head_ref and old == ZERO_SHA for ref, old, new in updates):
        populated = run_git(config.target, "read-tree", "-m", "-u", "HEAD", check=False)
        if populated.returncode != 0:
            log(f"Could not check out {head_ref}: {populated.stderr.strip()}")
        # end if
    # end if
# end def


def ensure_origin(config: RebrandConfig) -> None:
    if not config.push_remote:
        return
    # end if
    current = run_git(config.target, "remote", "get-url", "origin", check=False)
    if current.returncode != 0:
        run_git(config.target, "remote", "add", "origin", config.push_remote)
    elif current.stdout.strip() != config.push_remote:
        run_git(config.target, "remote", "set-url", "origin", config.push_remote)
    # end if
# end def


def push_refs(config: RebrandConfig, refs: list[str], log: Callable[[str], None]) -> None:
    if not config.push_remote:
        raise RebrandError("pushing needs REBRAND_PUSH_REMOTE")
    # end if
    log(f"Pushing {len(refs)} refs to origin …")
    run_git(config.target, "push", "--atomic", "origin", *(f"{ref}:{ref}" for ref in refs))
# end def


def log_line(message: str) -> None:
    print(message, flush=True)
# end def


def run(config: RebrandConfig, options: RunOptions, log: Callable[[str], None] = log_line) -> RunResult:
    result = RunResult()
    rules = build_rules(config)
    git_dir = ensure_target(config.target)
    assert_outside_work_tree(Path(__file__), config.target, git_dir)
    default_branch = ensure_mirror(config, options.fetch, log)
    target_reader = ObjectReader(git_dir)
    reader = ObjectReader(config.upstream_dir)
    writer = ObjectWriter(git_dir)
    try:
        state = load_state(git_dir, target_reader)
        fingerprint = config.fingerprint()
        incremental = not options.full and not options.verify
        if incremental and state.sha and state.fingerprint != fingerprint:
            raise RebrandError("the rewrite settings changed since the last run: rerun with --full (and --force to move the branches)")
        # end if
        if incremental:
            missing = [new for new in state.commit_map.values() if not writer.has(new)]
            if missing:
                raise RebrandError(f"{len(missing)} mapped commits are missing from the fork: rerun with --full")
            # end if
        # end if
        commit_map = dict(state.commit_map) if incremental else {}
        rewriter = Rewriter(
            reader=reader,
            writer=writer,
            rules=rules,
            identities=build_identity_mapper(config),
            keep_paths=config.keep_paths,
            commit_map=commit_map,
        )
        upstream = list_refs(config.upstream_dir)
        todo = [sha for sha in git(config.upstream_dir, "rev-list", "--reverse", "--topo-order", "--all").split() if sha not in commit_map]
        if todo:
            log(f"Rewriting {len(todo)} commits …")
        # end if
        for sha in todo:
            rewriter.rewrite_commit(sha)
        # end for
        result.rewritten = len(todo)
        if options.verify:
            for old, stored in sorted(state.commit_map.items()):
                rebuilt = commit_map.get(old, "")
                if rebuilt != stored:
                    result.mismatches.append((old, stored, rebuilt))
                # end if
            # end for
            return result
        # end if
        desired = desired_refs(rules, rewriter, upstream)
        current = {ref: info[0] for ref, info in list_refs(git_dir).items()}
        rewritten = set(commit_map.values()) | set(state.commit_map.values())
        plan = plan_updates(
            config.target, git_dir, target_reader, writer, desired, current, state.refs, rewritten, options.force, result, log
        )
        updates = plan.updates
        if options.dry_run:
            result.updates = updates
            return result
        # end if
        head_ref = checked_out_ref(config.target)
        if head_ref and head_ref not in current and default_branch:
            run_git(config.target, "symbolic-ref", "HEAD", map_ref_name(rules, f"refs/heads/{default_branch}"))
        # end if
        moved, remaining, failed = move_checked_out(config, updates, log)
        result.skipped += failed
        new_state = State(commit_map=commit_map, refs=dict(state.refs), fingerprint=fingerprint, sha=state.sha)
        for ref, old, new in moved + remaining:
            if new == ZERO_SHA:
                new_state.refs.pop(ref, None)
            # end if
        # end for
        new_state.refs.update({ref: sha for ref, sha in plan.recorded.items() if ref not in failed})
        state_changed = not state.sha or new_state.serialize() != state.serialize()
        state_commit = write_state_commit(writer, new_state, f"{len(commit_map)} commits, {result.rewritten} new") if state_changed else ""
        if remaining or state_commit:
            apply_transaction(config, git_dir, remaining, state_commit, state.sha, log)
        # end if
        result.updates = moved + remaining
        result.state_written = bool(state_commit)
        ensure_origin(config)
        if options.push if options.push is not None else config.push:
            push_refs(config, sorted(new_state.refs), log)
        # end if
        if writer.written:
            run_git(config.target, "gc", "--auto", "--quiet", check=False)
        # end if
        return result
    finally:
        reader.close()
        target_reader.close()
        writer.close()
    # end try
# end def
