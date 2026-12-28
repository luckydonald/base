"""The save-plan hook commits every plan with an up to date table of contents, and never loses a plan over it."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BASE = ROOT / "scripts" / "°base"


class SavePlanTocTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.repo = self.temp / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "Plan Hook Test")
        self.git("config", "user.email", "plan-hook@example.test")
        self.git("config", "core.hooksPath", str(self.temp / "no-hooks"))
        self.git("commit", "--allow-empty", "-qm", "Initial commit")
        self.source = self.temp / ".claude" / "plans" / "draft.md"
        self.source.parent.mkdir(parents=True)

    def git(self, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True, text=True).stdout

    def run_hook(self, base: Path = BASE, **payload: object) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(
            [sys.executable, str(base / "ai/hooks/save-plan/hook.py")], cwd=self.repo, text=True, capture_output=True,
            input=json.dumps({"session_id": "toc-session", **payload}), timeout=20,
            env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.repo), "TMPDIR": str(self.temp)},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def write_plan(self, content: str, base: Path = BASE) -> subprocess.CompletedProcess[str]:
        self.source.write_text(content, encoding="utf-8")
        return self.run_hook(base, tool_name="Write", tool_input={"file_path": str(self.source), "content": content})

    def committed_plan(self, name: str = "001_plan.md") -> str:
        self.assertEqual(self.git("status", "--porcelain"), "")
        return self.git("show", f"HEAD:ai/plans/{name}")

    def commit_count(self) -> int:
        return int(self.git("rev-list", "--count", "HEAD"))

    def copy_of_base(self) -> Path:
        base = self.temp / "copy" / "scripts" / "°base"
        for part in ("ai", "git", "markdown"):
            shutil.copytree(BASE / part, base / part, ignore=shutil.ignore_patterns("__pycache__"))
        return base

    def test_commits_the_plan_with_its_toc(self) -> None:
        self.write_plan("# Plan\n\n## Step (done)\n")
        plan = self.committed_plan()
        self.assertIn("###### Table of Content\n<!-- ToC -->\n", plan)
        self.assertIn("  - [Table of Content](#table-of-content)\n  - [Step (done)](#step-done)\n", plan)

    def test_revision_updates_the_toc(self) -> None:
        self.write_plan("# Plan\n\n## Old\n")
        self.write_plan("# Plan\n\n## New\n")
        plan = self.committed_plan()
        self.assertIn("[New](#new)", plan)
        self.assertNotIn("[Old]", plan)

    def test_same_plan_again_adds_no_commit(self) -> None:
        plan = "# Plan\n\n## Step\n"
        self.write_plan(plan)
        count = self.commit_count()
        self.write_plan(plan)
        self.assertEqual(self.commit_count(), count)

    def test_todos_section_gets_into_the_toc(self) -> None:
        self.write_plan("# Plan\n\n## Step\n")
        todos = [{"content": "Do it", "status": "pending"}]
        self.run_hook(tool_name="TodoWrite", tool_input={"todos": todos})
        self.assertIn("  - [Todos](#todos)\n", self.committed_plan())
        count = self.commit_count()
        self.run_hook(tool_name="TodoWrite", tool_input={"todos": todos})
        self.assertEqual(self.commit_count(), count)

    def test_forwarded_plan_is_still_recognized_in_a_codex_prompt(self) -> None:
        """`save-prompt` finds the plan in the prompt by the text of the saved file, which has a ToC the prompt lacks."""
        steps = "\n".join(f"- Step {number}: do something which makes this plan long enough." for number in range(20))
        for intro in ("\n\n", "\n"):
            with self.subTest(intro):
                plan = f"# Plan{intro}Intro.\n\n## Steps\n\n{steps}"
                self.write_plan(plan)
                prompt = f"A previous agent made a plan.\n\n{plan}\n\nAnd this."
                result = subprocess.run(
                    [sys.executable, str(BASE / "ai/hooks/save-prompt/hook.py"), "codex"], cwd=self.repo, text=True,
                    capture_output=True, input=json.dumps({"session_id": "other", "prompt": prompt}), timeout=20,
                    env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.repo), "TMPDIR": str(self.temp)},
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                log = self.repo / "ai" / "prompt.md"
                self.assertEqual(
                    log.read_text(encoding="utf-8"),
                    "> › Implement the [Plan](./plans/001_plan.md). <kbd>cleared</kbd>\n\n› And this.\n\n",
                )
                log.unlink()

    def test_unpaired_marker_keeps_the_plan_as_written(self) -> None:
        content = "# Plan\n\n<!-- ToC -->\n\n## Step\n"
        result = self.write_plan(content)
        self.assertEqual(self.committed_plan(), content)
        self.assertIn("without updating its table of contents", result.stderr)

    def test_broken_or_missing_library_does_not_stop_the_commit(self) -> None:
        base = self.copy_of_base()
        toc_module = base / "markdown" / "°toc_lib" / "toc.py"
        toc_module.write_text("this is no Python\n", encoding="utf-8")
        self.write_plan("# Plan\n\n## Broken\n", base)
        self.assertEqual(self.committed_plan(), "# Plan\n\n## Broken\n")

        shutil.rmtree(base / "markdown")
        self.write_plan("# Plan\n\n## Missing\n", base)
        self.assertEqual(self.committed_plan(), "# Plan\n\n## Missing\n")


if __name__ == "__main__":
    unittest.main()
