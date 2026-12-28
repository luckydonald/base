"""Tests for save-plan/hook.py's Claude ExitPlanMode decision recording
(accept / accept+auto-mode / accept+note), added alongside the existing plan
text snapshot behavior. See
ai/°base/plans/067_plan-record-plan-and-command-approval-decision-options-and-v.md's
Phase 4 for how each signal was confirmed against real payloads.
"""
from __future__ import annotations

import importlib
import json
import tempfile
import unittest
import uuid
from pathlib import Path

_routing = importlib.import_module("scripts.°base.tests.test_ai_hooks_base_routing")
PLAN_HOOK = _routing.PLAN_HOOK
PROMPT_HOOK = _routing.PROMPT_HOOK
CORRECTION_NOTE = (
    "Note: The user's next message may contain a correction or preference. Pay close attention — "
    "if they explain what went wrong or how they'd prefer you to work, consider saving that to memory for future sessions."
)
init_repo = _routing.init_repo
last_subject = _routing.last_subject
run_git = _routing.run_git
run_hook = _routing.run_hook


def _query_md(repo: Path) -> Path:
    return repo / "ai" / "prompt.md"


def _write_transcript(tmp_dir: Path, tool_use_id: str, note: str | None) -> str:
    """A minimal transcript with one ExitPlanMode tool_use/tool_result pair,
    optionally followed by a sibling `text` block (the interjected note)."""
    content = [{"type": "tool_result", "tool_use_id": tool_use_id, "content": "ok", "is_error": False}]
    if note is not None:
        content.append({"type": "text", "text": note})
    lines = [
        {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": tool_use_id, "name": "ExitPlanMode", "input": {"plan": "# Plan\n"}},
        ]}},
        {"type": "user", "message": {"role": "user", "content": content}},
    ]
    path = tmp_dir / "transcript.jsonl"
    path.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")
    return str(path)


def _write_rejection_transcript(tmp_dir: Path, tool_use_id: str, reason: str | None) -> str:
    """A minimal transcript with one denied ExitPlanMode tool_use/tool_result
    pair, mirroring Claude Code's actual generic rejection wrapper."""
    if reason:
        content = (
            "The user doesn't want to proceed with this tool use. The tool use was rejected "
            "(eg. if it was a file edit, the new_string was NOT written to the file). "
            f"To tell you how to proceed, the user said:\n{reason}"
        )
    else:
        content = (
            "The user doesn't want to proceed with this tool use. The tool use was rejected "
            "(eg. if it was a file edit, the new_string was NOT written to the file). "
            "STOP what you are doing and wait for the user to tell you how to proceed."
        )
    lines = [
        {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": tool_use_id, "name": "ExitPlanMode", "input": {"plan": "# Plan\n"}},
        ]}},
        {"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": tool_use_id, "content": content, "is_error": True},
        ]}},
    ]
    path = tmp_dir / f"transcript-{tool_use_id}.jsonl"
    path.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")
    return str(path)


def _write_double_rejection_transcript(
    tmp_dir: Path, first_id: str, first_reason: str | None, second_id: str, second_reason: str | None
) -> str:
    """A transcript with two denied ExitPlanMode calls in a row (a plan
    edited and resubmitted after the first denial, then denied again) with no
    intervening `UserPromptSubmit` -- the exact shape that used to let both
    denials pile up unrecorded and get flushed into a single commit."""
    def _content(reason: str | None) -> str:
        if reason:
            return (
                "The user doesn't want to proceed with this tool use. The tool use was rejected "
                "(eg. if it was a file edit, the new_string was NOT written to the file). "
                f"To tell you how to proceed, the user said:\n{reason}"
            )
        return (
            "The user doesn't want to proceed with this tool use. The tool use was rejected "
            "(eg. if it was a file edit, the new_string was NOT written to the file). "
            "STOP what you are doing and wait for the user to tell you how to proceed."
        )

    lines = [
        {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": first_id, "name": "ExitPlanMode", "input": {"plan": "# Plan\n"}},
        ]}},
        {"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": first_id, "content": _content(first_reason), "is_error": True},
        ]}},
        {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": second_id, "name": "ExitPlanMode", "input": {"plan": "# Plan v2\n"}},
        ]}},
        {"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": second_id, "content": _content(second_reason), "is_error": True},
        ]}},
    ]
    path = tmp_dir / f"transcript-{first_id}-{second_id}.jsonl"
    path.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")
    return str(path)


def _user_prompt_submit_payload(*, session_id: str, transcript_path: str, prompt: str = "commit") -> dict:
    # "commit" is in save-prompt/hook.py's SKIP_PROMPTS, so this exercises the
    # rejection scan without also logging an unrelated prompt entry.
    return {
        "hook_event_name": "UserPromptSubmit",
        "session_id": session_id,
        "prompt": prompt,
        "transcript_path": transcript_path,
    }


def _exit_plan_mode_payload(*, session_id: str, tool_use_id: str, transcript_path: str, permission_mode: str = "default") -> dict:
    return {
        "hook_event_name": "PostToolUse",
        "session_id": session_id,
        "tool_name": "ExitPlanMode",
        "tool_use_id": tool_use_id,
        "tool_input": {},
        "tool_response": {"plan": "# Plan\n\nDo the thing.", "isAgent": False, "filePath": "/tmp/plan.md"},
        "permission_mode": permission_mode,
        "transcript_path": transcript_path,
    }


class PlanDecisionRecordingTests(unittest.TestCase):
    def test_plain_accept_records_plain_decision(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "consumer"
            init_repo(repo, "https://github.com/example/consumer.git")
            transcript = _write_transcript(Path(tmp), "toolu_plain", note=None)

            run_hook(
                repo, PLAN_HOOK,
                _exit_plan_mode_payload(session_id="s1", tool_use_id="toolu_plain", transcript_path=transcript),
                "claude",
            )

            content = _query_md(repo).read_text(encoding="utf-8")
            self.assertIn("Plan accepted.", content)
            self.assertNotIn("auto mode", content)

    def test_auto_mode_accept_records_auto_mode_decision(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "consumer"
            init_repo(repo, "https://github.com/example/consumer.git")
            transcript = _write_transcript(Path(tmp), "toolu_auto", note=None)

            run_hook(
                repo, PLAN_HOOK,
                _exit_plan_mode_payload(
                    session_id="s2", tool_use_id="toolu_auto", transcript_path=transcript,
                    permission_mode="auto",
                ),
                "claude",
            )

            content = _query_md(repo).read_text(encoding="utf-8")
            self.assertIn("Plan accepted, auto mode.", content)

    def test_accept_with_note_records_note_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "consumer"
            init_repo(repo, "https://github.com/example/consumer.git")
            transcript = _write_transcript(Path(tmp), "toolu_note", note="littlepip is best pony")

            run_hook(
                repo, PLAN_HOOK,
                _exit_plan_mode_payload(
                    session_id="s3", tool_use_id="toolu_note", transcript_path=transcript,
                    permission_mode="auto",
                ),
                "claude",
            )

            content = _query_md(repo).read_text(encoding="utf-8")
            self.assertIn("Plan accepted:", content)
            self.assertIn("littlepip is best pony", content)
            # A note takes precedence over the auto-mode label per the design.
            self.assertNotIn("Plan accepted, auto mode.", content)

    def test_plan_snapshot_file_is_still_written_alongside_the_decision(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "consumer"
            init_repo(repo, "https://github.com/example/consumer.git")
            transcript = _write_transcript(Path(tmp), "toolu_snap", note=None)

            run_hook(
                repo, PLAN_HOOK,
                _exit_plan_mode_payload(session_id="s4", tool_use_id="toolu_snap", transcript_path=transcript),
                "claude",
            )

            plans = list((repo / "ai" / "plans").glob("*.md"))
            self.assertEqual(len(plans), 1)
            self.assertIn("Do the thing.", plans[0].read_text(encoding="utf-8"))
            self.assertIn("Plan accepted.", _query_md(repo).read_text(encoding="utf-8"))

    def test_codex_accept_does_not_record_a_decision(self):
        """Decision recording is Claude-only for now -- Phase 3 found no
        text-carrying decision path for Codex/Copilot to record yet."""
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "consumer"
            init_repo(repo, "https://github.com/example/consumer.git")

            run_hook(
                repo, PLAN_HOOK,
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": "s5",
                    "tool_name": "ExitPlanMode",
                    "tool_use_id": "toolu_codex",
                    "tool_input": {"plan": "# Plan\n\nDo the thing."},
                    "permission_mode": "default",
                },
                "codex",
            )

            self.assertFalse(_query_md(repo).exists())


class PlanDenialRecordingTests(unittest.TestCase):
    """Every git-committing hook's `main()` calls `_lib.flush_pending_rejections`
    up front, which scans the transcript for denied ExitPlanMode calls (via
    `PLAN_REJECTION_SPEC`), since no hook fires directly on denial -- see
    Phase 4 in plan 067 for the original discovery, and this repo's
    `001_flush-pending-plan-command-denials...` plan for why it moved from a
    save-prompt-only check to every hook."""

    def test_deny_with_reason_records_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "consumer"
            init_repo(repo, "https://github.com/example/consumer.git")
            # `_REJECTIONS_STATE_FILE` lives at a fixed path outside `tmp`, so
            # tool_use_ids must be unique across test *runs* (not just within
            # one), or a rerun sees them as already-recorded and no-ops.
            tool_use_id = f"toolu_deny_reason_{uuid.uuid4().hex}"
            transcript = _write_rejection_transcript(Path(tmp), tool_use_id, "change the approach")

            run_hook(
                repo, PROMPT_HOOK,
                _user_prompt_submit_payload(session_id="d1", transcript_path=transcript),
                "claude",
            )

            content = _query_md(repo).read_text(encoding="utf-8")
            self.assertIn("Plan denied:", content)
            self.assertIn("change the approach", content)

    def test_deny_reason_drops_the_appended_correction_note(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "consumer"
            init_repo(repo, "https://github.com/example/consumer.git")
            tool_use_id = f"toolu_deny_note_{uuid.uuid4().hex}"
            transcript = _write_rejection_transcript(
                Path(tmp), tool_use_id, f"change the approach\n\n{CORRECTION_NOTE}",
            )

            run_hook(
                repo, PROMPT_HOOK,
                _user_prompt_submit_payload(session_id="d3", transcript_path=transcript),
                "claude",
            )

            content = _query_md(repo).read_text(encoding="utf-8")
            self.assertIn("Plan denied:", content)
            self.assertIn("change the approach", content)
            self.assertNotIn("next message may contain", content)

    def test_deny_with_only_the_correction_note_records_plain_denial(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "consumer"
            init_repo(repo, "https://github.com/example/consumer.git")
            tool_use_id = f"toolu_deny_note_only_{uuid.uuid4().hex}"
            transcript = _write_rejection_transcript(Path(tmp), tool_use_id, CORRECTION_NOTE)

            run_hook(
                repo, PROMPT_HOOK,
                _user_prompt_submit_payload(session_id="d4", transcript_path=transcript),
                "claude",
            )

            content = _query_md(repo).read_text(encoding="utf-8")
            self.assertIn("Plan denied.", content)
            self.assertNotIn("Plan denied:", content)
            self.assertNotIn("next message may contain", content)

    def test_deny_without_reason_records_plain_denial(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "consumer"
            init_repo(repo, "https://github.com/example/consumer.git")
            tool_use_id = f"toolu_deny_plain_{uuid.uuid4().hex}"
            transcript = _write_rejection_transcript(Path(tmp), tool_use_id, None)

            run_hook(
                repo, PROMPT_HOOK,
                _user_prompt_submit_payload(session_id="d2", transcript_path=transcript),
                "claude",
            )

            content = _query_md(repo).read_text(encoding="utf-8")
            self.assertIn("Plan denied.", content)
            self.assertNotIn("Plan denied:", content)

    def test_denial_is_not_recorded_twice(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "consumer"
            init_repo(repo, "https://github.com/example/consumer.git")
            tool_use_id = f"toolu_deny_once_{uuid.uuid4().hex}"
            transcript = _write_rejection_transcript(Path(tmp), tool_use_id, "no thanks")

            payload = _user_prompt_submit_payload(session_id="d3", transcript_path=transcript)
            run_hook(repo, PROMPT_HOOK, payload, "claude")
            run_hook(repo, PROMPT_HOOK, payload, "claude")

            content = _query_md(repo).read_text(encoding="utf-8")
            self.assertEqual(content.count("Plan denied:"), 1)

    def test_two_pending_denials_get_two_separate_commits(self):
        """Regression test: when two ExitPlanMode denials pile up unrecorded
        (no `UserPromptSubmit` fired between them, e.g. the plan was edited
        and resubmitted right after the first denial), each must land in its
        own commit instead of being joined into a single commit covering
        both -- see `_lib.flush_pending_rejections`'s docstring."""
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "consumer"
            init_repo(repo, "https://github.com/example/consumer.git")
            first_id = f"toolu_deny_first_{uuid.uuid4().hex}"
            second_id = f"toolu_deny_second_{uuid.uuid4().hex}"
            transcript = _write_double_rejection_transcript(
                Path(tmp), first_id, "change the approach", second_id, None
            )

            before = run_git(repo, "rev-list", "--count", "HEAD").stdout.strip()
            run_hook(
                repo, PROMPT_HOOK,
                _user_prompt_submit_payload(session_id="d5", transcript_path=transcript),
                "claude",
            )
            after = run_git(repo, "rev-list", "--count", "HEAD").stdout.strip()

            self.assertEqual(int(after) - int(before), 2)

            log = run_git(repo, "log", f"-{after}", "--pretty=%s").stdout.strip().splitlines()
            plan_decision_commits = [s for s in log if s == "ai: save plan decision"]
            self.assertEqual(len(plan_decision_commits), 2)

            # prompt.md is append-only, so HEAD~1 has just the first denial's
            # block and HEAD (cumulative) adds the second denial's block on
            # top -- each commit's diff is exactly one denial.
            first_commit_content = run_git(repo, "show", "HEAD~1:ai/prompt.md").stdout
            second_commit_diff = run_git(repo, "diff", "HEAD~1", "HEAD", "--", "ai/prompt.md").stdout
            self.assertIn("Plan denied:", first_commit_content)
            self.assertIn("change the approach", first_commit_content)
            self.assertNotIn("Plan denied.", first_commit_content)
            added_lines = [
                line for line in second_commit_diff.splitlines()
                if line.startswith("+") and not line.startswith("+++")
            ]
            self.assertIn("+❯ Plan denied.", added_lines)
            self.assertFalse(any("change the approach" in line for line in added_lines))

    def test_denials_interleave_with_plan_revision_commits(self):
        """The real ordering bug (`dd2c4bfe`): a denial must commit *before*
        the next plan-revision commit made by `save-plan` itself, not get
        batched up and flushed later by `save-prompt`. Simulates the actual
        timeline -- deny plan v1, edit to v2 (denial-1 must flush first), deny
        v2, edit to v3 (denial-2 must flush first) -- using only `save-plan`'s
        own `Write` hook as the trigger, never `save-prompt`."""
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "consumer"
            init_repo(repo, "https://github.com/example/consumer.git")
            session_id = f"s-order-{uuid.uuid4().hex}"
            plan_file = str(Path(tmp) / ".claude" / "plans" / "plan.md")
            transcript_path = str(Path(tmp) / "transcript.jsonl")
            Path(transcript_path).write_text("", encoding="utf-8")

            def _write_payload(content: str) -> dict:
                return {
                    "hook_event_name": "PostToolUse",
                    "session_id": session_id,
                    "tool_name": "Write",
                    "tool_input": {"file_path": plan_file, "content": content},
                    "transcript_path": transcript_path,
                }

            def _append_denial(tool_use_id: str, reason: str | None) -> None:
                if reason:
                    content = (
                        "The user doesn't want to proceed with this tool use. The tool use was "
                        "rejected (eg. if it was a file edit, the new_string was NOT written to "
                        f"the file). To tell you how to proceed, the user said:\n{reason}"
                    )
                else:
                    content = (
                        "The user doesn't want to proceed with this tool use. The tool use was "
                        "rejected (eg. if it was a file edit, the new_string was NOT written to "
                        "the file). STOP what you are doing and wait for the user to tell you how "
                        "to proceed."
                    )
                lines = [
                    {"type": "assistant", "message": {"role": "assistant", "content": [
                        {"type": "tool_use", "id": tool_use_id, "name": "ExitPlanMode", "input": {"plan": "# Plan\n"}},
                    ]}},
                    {"type": "user", "message": {"role": "user", "content": [
                        {"type": "tool_result", "tool_use_id": tool_use_id, "content": content, "is_error": True},
                    ]}},
                ]
                with open(transcript_path, "a", encoding="utf-8") as f:
                    for line in lines:
                        f.write(json.dumps(line) + "\n")

            # Same title/slug across revisions (matching real plan-revision
            # history -- only the body changes), so each Write hits the
            # "same filename, updated content" path rather than the
            # slug-changed rename path.
            # Plan v1: no denial pending yet -- establishes the session.
            run_hook(repo, PLAN_HOOK, _write_payload("# Plan\n\nDo the thing."), "claude")

            # Denied, then edited to v2: denial-1 must flush before v2's commit.
            _append_denial(f"toolu_{uuid.uuid4().hex}", "change the approach")
            run_hook(repo, PLAN_HOOK, _write_payload("# Plan\n\nDo the other thing."), "claude")

            # Denied again, then edited to v3: denial-2 must flush before v3's commit.
            _append_denial(f"toolu_{uuid.uuid4().hex}", None)
            run_hook(repo, PLAN_HOOK, _write_payload("# Plan\n\nDo the final thing."), "claude")

            subjects = run_git(repo, "log", "-5", "--pretty=%s").stdout.strip().splitlines()
            # Newest first: v3, denial-2, v2, denial-1, v1.
            self.assertTrue(subjects[0].startswith("ai: save plan "))
            self.assertEqual(subjects[1], "ai: save plan decision")
            self.assertTrue(subjects[2].startswith("ai: save plan "))
            self.assertEqual(subjects[3], "ai: save plan decision")
            self.assertTrue(subjects[4].startswith("ai: save plan "))

            self.assertIn("change the approach", run_git(repo, "show", "HEAD~3:ai/prompt.md").stdout)

    def test_accepted_call_is_not_recorded_as_denied(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "consumer"
            init_repo(repo, "https://github.com/example/consumer.git")
            tool_use_id = f"toolu_deny_accept_control_{uuid.uuid4().hex}"
            transcript = _write_transcript(Path(tmp), tool_use_id, note=None)

            run_hook(
                repo, PROMPT_HOOK,
                _user_prompt_submit_payload(session_id="d4", transcript_path=transcript),
                "claude",
            )

            self.assertFalse(_query_md(repo).exists())


class PlanSlugRenameTests(unittest.TestCase):
    """Regression test: `git rm --force` on the sole file left in `ai/plans/`
    also removes that now-empty directory (confirmed with a standalone repro
    during this bug's investigation), so a slug-changed revision -- which
    does `_git_rm(old_relpath)` then `new_path.write_text(...)` -- used to
    fail with FileNotFoundError whenever the plan title changed between
    Write calls in the same session."""

    def test_write_with_changed_title_renames_without_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "consumer"
            init_repo(repo, "https://github.com/example/consumer.git")
            session_id = f"s-rename-{uuid.uuid4().hex}"
            plan_file = str(Path(tmp) / ".claude" / "plans" / "plan.md")

            def _write_payload(content: str) -> dict:
                return {
                    "hook_event_name": "PostToolUse",
                    "session_id": session_id,
                    "tool_name": "Write",
                    "tool_input": {"file_path": plan_file, "content": content},
                }

            run_hook(repo, PLAN_HOOK, _write_payload("# Plan A\n\nDo the thing."), "claude")
            plans_before = sorted((repo / "ai" / "plans").glob("*.md"))
            self.assertEqual(len(plans_before), 1)

            # Different title -> different slug -> hits the rename path,
            # which used to fail because ai/plans/ no longer existed after
            # git rm removed plans_before[0] (the directory's only file).
            run_hook(repo, PLAN_HOOK, _write_payload("# Plan B\n\nDo a different thing."), "claude")

            plans_after = sorted((repo / "ai" / "plans").glob("*.md"))
            self.assertEqual(len(plans_after), 1)
            self.assertNotEqual(plans_before[0].name, plans_after[0].name)
            self.assertIn("Do a different thing.", plans_after[0].read_text(encoding="utf-8"))


class PlanReadFromDiskTests(unittest.TestCase):
    """`ExitPlanMode` re-reads the plan file from disk, so Bash edits that fired no `Write`/`Edit` hook still land."""

    def _write_payload(self, session_id: str, plan_file: Path, content: str) -> dict:
        return {
            "hook_event_name": "PostToolUse",
            "session_id": session_id,
            "tool_name": "Write",
            "tool_input": {"file_path": str(plan_file), "content": content},
        }

    def _exit_payload(self, session_id: str, plan_file: Path, stale_plan: str) -> dict:
        return {
            "hook_event_name": "PostToolUse",
            "session_id": session_id,
            "tool_name": "ExitPlanMode",
            "tool_input": {},
            "tool_response": {"plan": stale_plan, "isAgent": False, "filePath": str(plan_file)},
        }

    def _plan_texts(self, repo: Path) -> list[str]:
        return [_routing.read_plan_without_toc(p) for p in sorted((repo / "ai" / "plans").glob("*.md"))]

    def test_exit_plan_mode_commits_the_on_disk_text_after_a_bash_edit(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "consumer"
            init_repo(repo, "https://github.com/example/consumer.git")
            session_id = f"s-disk-{uuid.uuid4().hex}"
            plan_file = Path(tmp) / ".claude" / "plans" / "plan.md"
            plan_file.parent.mkdir(parents=True)
            plan_file.write_text("# Plan A\n\nOriginal.", encoding="utf-8")

            run_hook(repo, PLAN_HOOK, self._write_payload(session_id, plan_file, "# Plan A\n\nOriginal."), "claude")
            plan_file.write_text("# Plan A\n\nEdited via bash.", encoding="utf-8")
            run_hook(repo, PLAN_HOOK, self._exit_payload(session_id, plan_file, "# Plan A\n\nOriginal."), "claude")

            self.assertEqual(self._plan_texts(repo), ["# Plan A\n\nEdited via bash.\n"])
            self.assertEqual(last_subject(repo).split(" ", 1)[0], "ai:")

    def test_exit_plan_mode_with_unchanged_file_adds_no_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "consumer"
            init_repo(repo, "https://github.com/example/consumer.git")
            session_id = f"s-same-{uuid.uuid4().hex}"
            plan_file = Path(tmp) / ".claude" / "plans" / "plan.md"
            plan_file.parent.mkdir(parents=True)
            plan_file.write_text("# Plan A\n\nSame.", encoding="utf-8")

            run_hook(repo, PLAN_HOOK, self._write_payload(session_id, plan_file, "# Plan A\n\nSame."), "claude")
            commits_before = run_git(repo, "log", "--format=%H", "--", "ai/plans").stdout
            run_hook(repo, PLAN_HOOK, self._exit_payload(session_id, plan_file, "# Plan A\n\nSame."), "claude")

            commits_after = run_git(repo, "log", "--format=%H", "--", "ai/plans").stdout
            self.assertEqual(commits_before, commits_after)

    def test_file_path_outside_a_plans_dir_falls_back_to_the_response_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "consumer"
            init_repo(repo, "https://github.com/example/consumer.git")
            other = Path(tmp) / "elsewhere" / "plan.md"
            other.parent.mkdir(parents=True)
            other.write_text("# Wrong\n\nNot a plan file.", encoding="utf-8")

            run_hook(
                repo, PLAN_HOOK,
                self._exit_payload(f"s-out-{uuid.uuid4().hex}", other, "# Plan C\n\nFrom the response."),
                "claude",
            )

            self.assertEqual(self._plan_texts(repo), ["# Plan C\n\nFrom the response.\n"])


class CopilotPlanDecisionRecordingTests(unittest.TestCase):
    def _write_events(self, home: Path, session_id: str, events: list[dict]) -> None:
        path = home / ".copilot" / "session-state" / session_id / "events.jsonl"
        path.parent.mkdir(parents=True)
        path.write_text("\n".join(json.dumps(event) for event in events) + "\n", encoding="utf-8")

    def test_stop_records_manual_and_autopilot_acceptances(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "consumer"
            home = Path(tmp) / "home"
            init_repo(repo, "https://github.com/example/consumer.git")
            session_id = f"copilot-accept-{uuid.uuid4().hex}"
            self._write_events(home, session_id, [
                {"type": "session.mode_changed", "data": {"previousMode": "plan", "newMode": "interactive"}},
                {"type": "session.mode_changed", "data": {"previousMode": "plan", "newMode": "autopilot"}},
            ])

            run_hook(
                repo, PLAN_HOOK,
                {"hook_event_name": "Stop", "session_id": session_id},
                "copilot", extra_env={"HOME": str(home)},
            )

            content = _query_md(repo).read_text(encoding="utf-8")
            self.assertIn("Plan accepted.", content)
            self.assertIn("Plan accepted, autopilot.", content)

    def test_exit_only_is_not_mistaken_for_an_acceptance_on_later_stop(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "consumer"
            home = Path(tmp) / "home"
            init_repo(repo, "https://github.com/example/consumer.git")
            session_id = f"copilot-exit-{uuid.uuid4().hex}"
            self._write_events(home, session_id, [
                {"type": "session.mode_changed", "data": {"previousMode": "plan", "newMode": "interactive"}},
            ])
            exit_payload = {
                "hook_event_name": "PostToolUse",
                "session_id": session_id,
                "tool_name": "exit_plan_mode",
                "tool_use_id": f"exit-{uuid.uuid4().hex}",
                "tool_response": {"sessionLog": "✅ Plan approved, exited plan mode (exit_only)"},
            }

            run_hook(repo, PLAN_HOOK, exit_payload, "copilot", extra_env={"HOME": str(home)})
            run_hook(
                repo, PLAN_HOOK,
                {"hook_event_name": "Stop", "session_id": session_id},
                "copilot", extra_env={"HOME": str(home)},
            )

            content = _query_md(repo).read_text(encoding="utf-8")
            self.assertIn("Plan exited.", content)
            self.assertNotIn("Plan accepted.", content)


if __name__ == "__main__":
    unittest.main()
