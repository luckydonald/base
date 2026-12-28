"""Tests for `scripts/dirty_ai_commits.py`."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from _git_test_helpers import git, init_repo, make_commit

SCRIPT = Path(__file__).resolve().parents[2] / "dirty_ai_commits.py"
PROJECT_FILE = "ai/.allowed-dirty-commits"
BASE_FILE = "ai/°base/.allowed-dirty-commits"


class DirtyAiCommitsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = Path(self.enterContext(tempfile.TemporaryDirectory())) / "project"
        self.repo.mkdir()
        init_repo(self.repo)
        self.first = self.commit("Initial commit")

    def commit(self, subject: str) -> str:
        self.count = getattr(self, "count", 0) + 1
        return make_commit(self.repo, "file.txt", subject, f"{self.count}\n")

    def run_script(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=self.repo, text=True, capture_output=True, timeout=20)

    def found(self, *args: str) -> list[str]:
        """The listed hashes, after checking that the exit code fits."""
        result = self.run_script(*args)
        shas = [line.split()[1] for line in result.stdout.splitlines()]
        self.assertEqual(result.returncode, 1 if shas else 0, result.stderr)
        return shas

    def test_finds_automatic_commits_only(self) -> None:
        for subject in (
            "[base] topic: ai: Run: Did something.",
            "[base] topic: ai: Plan: Do something.",
            "[backend] skills: Mentioned `ai: updated prompt`.",
            "ai: Renamed `query.md` to `prompt.md`.",
        ):
            self.commit(subject)
        self.assertEqual(self.found(), [])

        dirty = [self.commit(subject) for subject in (
            "ai: updated prompt",
            "[base] ai: updated prompt",
            "[base] PROJ-12: ai: save decision which-one",
            "ai: save plan decision",
            "ai: save plan 001_some-plan",
            "ai: Todo added",
            "ai: agent 001.abc results",
            "ai: record memory MEMORY",
            "ai: sync codex memory",
            "[base] [TODOs] synced todos for base.",
        )]
        self.assertEqual(self.found(), dirty[::-1])

    def test_skips_allowed_commits_of_both_files(self) -> None:
        old, other, new = (self.commit("ai: updated prompt") for _ in range(3))
        for name, sha in ((PROJECT_FILE, old), (BASE_FILE, other)):
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"{sha}\n", encoding="utf-8")
        self.assertEqual(self.found(), [new])

    def test_allow_records_full_hashes_once(self) -> None:
        sha = self.commit("ai: updated prompt")
        self.assertEqual(self.run_script("--allow", "HEAD", sha[:10]).returncode, 0)
        self.assertEqual(self.run_script("--allow", sha).returncode, 0)
        self.assertEqual((self.repo / PROJECT_FILE).read_text(encoding="utf-8"), f"{sha}\n")
        self.assertEqual(self.found(), [])

    def test_allow_writes_to_the_base_folder_inside_the_base(self) -> None:
        self.repo = self.repo.rename(self.repo.with_name("base"))
        git(["remote", "add", "origin", "https://github.com/luckydonald/base.git"], self.repo)
        sha = self.commit("ai: updated prompt")
        self.assertEqual(self.run_script("--allow", sha).returncode, 0)
        self.assertEqual((self.repo / BASE_FILE).read_text(encoding="utf-8"), f"{sha}\n")
        self.assertFalse((self.repo / PROJECT_FILE).exists())

    def test_abbreviated_hash_in_the_file_is_an_error(self) -> None:
        sha = self.commit("ai: updated prompt")
        path = self.repo / PROJECT_FILE
        path.parent.mkdir()
        path.write_text(f"{sha[:10]}\n", encoding="utf-8")
        result = self.run_script()
        self.assertEqual((result.returncode, result.stdout), (2, ""))
        self.assertIn(f"{PROJECT_FILE}:1: expected one full commit hash", result.stderr)

    def test_range_and_max_count_limit_the_search(self) -> None:
        old = self.commit("ai: updated prompt")
        self.commit("Work")
        self.assertEqual(self.found("HEAD^..HEAD"), [])
        self.assertEqual(self.found("--max-count", "1"), [])
        self.assertEqual(self.found(f"{self.first}..HEAD"), [old])
        self.assertEqual(self.run_script("missing..HEAD").returncode, 2)

    def test_tells_pushed_from_unpushed(self) -> None:
        pushed = self.commit("ai: updated prompt")
        git(["update-ref", "refs/remotes/origin/master", pushed], self.repo)
        unpushed = self.commit("ai: updated prompt")
        lines = self.run_script().stdout.splitlines()
        self.assertEqual([line.split()[:2] for line in lines], [["unpushed", unpushed], ["pushed", pushed]])


if __name__ == "__main__":
    unittest.main()
