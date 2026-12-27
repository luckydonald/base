"""Tests for rebrand-fork: the replacement rules, the env file, and full versus incremental rewrites of real repositories."""

from __future__ import annotations

import importlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "git"))

config_module = importlib.import_module("°rebrand_lib.config")
env_file = importlib.import_module("°rebrand_lib.env_file")
rules_module = importlib.import_module("°rebrand_lib.rules")
sync = importlib.import_module("°rebrand_lib.sync")
state_module = importlib.import_module("°rebrand_lib.state")

OLD_IDENTITY = ("Old Person", "old.person@alice.example")
NEW_IDENTITY = ("New Person", "new.person@new.example")
ROOT_IDENTITY = ("Empty Bot", "empty-bot@example.com")
FORK_IDENTITY = ("Fork Owner", "fork-owner@example.org")


def settings(target: Path, upstream: Path, **extra: str) -> dict[str, str]:
    values = {
        "REBRAND_UPSTREAM_URL": str(upstream),
        "REBRAND_TARGET": str(target),
        "REBRAND_OLD_OWNER": "alice",
        "REBRAND_NEW_OWNER": "bob-carol",
        "REBRAND_OLD_NAME": "base",
        "REBRAND_NEW_NAME": "stem",
        "REBRAND_OLD_AUTHOR_NAME": OLD_IDENTITY[0],
        "REBRAND_OLD_AUTHOR_EMAIL": OLD_IDENTITY[1],
        "REBRAND_NEW_AUTHOR_NAME": NEW_IDENTITY[0],
        "REBRAND_NEW_AUTHOR_EMAIL": NEW_IDENTITY[1],
        "REBRAND_EXCLUDE": "(?i)merge[-_ ]base(?![A-Za-z0-9])\nkeep-alice-here",
    }
    values.update(extra)
    return values
# end def


def make_rules(**extra: str) -> object:
    config = config_module.load_config(settings(Path("/nonexistent/target"), Path("/nonexistent/upstream"), **extra))
    return rules_module.build_rules(config)
# end def


def apply(text: str, **extra: str) -> str:
    return make_rules(**extra).apply(text.encode("utf-8")).decode("utf-8")
# end def


class RulesTest(unittest.TestCase):
    def test_whole_words_only(self) -> None:
        text = "rebase database codebase base64 baseline bases Based BaseModel isBase"
        self.assertEqual(apply(text), text)
    # end def

    def test_separators_and_case_variants(self) -> None:
        self.assertEqual(apply("base Base BASE"), "stem Stem STEM")
        self.assertEqual(apply("scripts/°base/git/get-base.py"), "scripts/°stem/git/get-stem.py")
        self.assertEqual(apply("[base] install-base base_branch BASE_GIT_REF"), "[stem] install-stem stem_branch STEM_GIT_REF")
    # end def

    def test_escaped_separators(self) -> None:
        self.assertEqual(apply("%C2%B0base \\302\\260base \\u00b0base \\xb0base M\\tbase.txt"), "%C2%B0stem \\302\\260stem \\u00b0stem \\xb0stem M\\tstem.txt")
    # end def

    def test_owner_in_urls_and_identifiers(self) -> None:
        self.assertEqual(apply("https://alice@github.com/alice/base.git"), "https://bob-carol@github.com/bob-carol/stem.git")
        self.assertEqual(apply("ALICE_EMAIL test_is_alice_base -home-alice-base"), "BOB_CAROL_EMAIL test_is_bob_carol_stem -home-bob-carol-stem")
        self.assertEqual(apply("aliceUtils malice"), "aliceUtils malice")
    # end def

    def test_exclusions_protect_their_matches(self) -> None:
        self.assertEqual(apply("git merge-base HEAD base; merge_base(); keep-alice-here alice"), "git merge-base HEAD stem; merge_base(); keep-alice-here bob-carol")
    # end def

    def test_glued_words_need_a_literal_and_an_exclusion_that_ends_at_the_word(self) -> None:
        self.assertEqual(apply("#setup-c-merge-basebase #setup-b-rebase-onto-basebase", REBRAND_REPLACE="basebase => stemstem"), "#setup-c-merge-stemstem #setup-b-rebase-onto-stemstem")
    # end def

    def test_extra_replacements_and_identity_text_come_first(self) -> None:
        text = "Old Person <old.person@alice.example>, x@alice.example"
        self.assertEqual(apply(text, REBRAND_REPLACE="@alice.example => @new.example"), "New Person <new.person@new.example>, x@new.example")
        self.assertEqual(apply(text, REBRAND_REPLACE_IDENTITY_TEXT="0"), "Old Person <old.person@bob-carol.example>, x@bob-carol.example")
    # end def

    def test_columns_stay_aligned(self) -> None:
        self.assertEqual(apply("│ alice      │\n│ base       │"), "│ bob-carol  │\n│ stem       │")
        self.assertEqual(apply("x = base  # two spaces stay"), "x = stem  # two spaces stay")
        self.assertEqual(apply("| alice | trailing alice  \n"), "| bob-carol | trailing bob-carol  \n")
    # end def
# end class


class EnvFileTest(unittest.TestCase):
    def test_parses_quotes_comments_and_multiline_values(self) -> None:
        text = 'export A=1  # note\n# comment\nB="x\\ny"\nC="\nfirst\n# skipped by split_lines\nsecond\n"\nD=\'raw \\n\'\n'
        values = env_file.parse_env_text(text)
        self.assertEqual(values["A"], "1")
        self.assertEqual(values["B"], "x\ny")
        self.assertEqual(config_module.split_lines(values["C"]), ("first", "second"))
        self.assertEqual(values["D"], "raw \\n")
    # end def

    def test_process_env_overrides_the_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fork.env"
            path.write_text("REBRAND_NEW_NAME=from-file\nREBRAND_NEW_OWNER=from-file\n")
            values = config_module.merged_env({"REBRAND_NEW_NAME": "from-env"}, path)
        # end with
        self.assertEqual(values["REBRAND_NEW_NAME"], "from-env")
        self.assertEqual(values["REBRAND_NEW_OWNER"], "from-file")
    # end def
# end class


def git(cwd: Path, *args: str, identity: tuple[str, str] = OLD_IDENTITY, date: str = "") -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": identity[0],
        "GIT_AUTHOR_EMAIL": identity[1],
        "GIT_COMMITTER_NAME": identity[0],
        "GIT_COMMITTER_EMAIL": identity[1],
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
    }
    if date:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = date
    # end if
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=True, env=env).stdout.strip()
# end def


class UpstreamBuilder:
    def __init__(self, repo: Path) -> None:
        self.repo = repo
        self.clock = 1_700_000_000
        repo.mkdir(parents=True)
        git(repo, "init", "--quiet", "-b", "base")
        git(repo, "commit", "--quiet", "--allow-empty", "-m", "Empty commit.", identity=ROOT_IDENTITY, date="1600000000 +0000")
    # end def

    def commit(self, message: str, files: dict[str, bytes], identity: tuple[str, str] = OLD_IDENTITY) -> str:
        for name, content in files.items():
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        # end for
        git(self.repo, "add", "--all")
        self.clock += 60
        git(self.repo, "commit", "--quiet", "-m", message, identity=identity, date=f"{self.clock} +0000")
        return git(self.repo, "rev-parse", "HEAD")
    # end def
# end class


def build_upstream(repo: Path) -> UpstreamBuilder:
    upstream = UpstreamBuilder(repo)
    upstream.commit("[base] Initial files of alice/base.", {
        "°base/tool.py": b'URL = "https://github.com/alice/base.git"  # see install-base\n',
        "docs/readme.md": b"Run `git merge-base` in the base repo, not a database.\n",
        "image.bin": b"\0binary base alice\0",
        "big.mp3": b"version https://git-lfs.github.com/spec/v1\noid sha256:base\nsize 4\n",
    })
    os.symlink("../°base/tool.py", repo / "docs" / "tool-link.py")
    upstream.commit("[base] Linked the tool.", {})
    git(repo, "checkout", "--quiet", "-b", "°base/feature")
    upstream.commit("[base] feature: Added a feature.", {"°base/feature.txt": b"base feature\n"})
    git(repo, "checkout", "--quiet", "base")
    upstream.commit("[base] docs: By someone else.", {"docs/other.md": b"other\n"}, identity=("Someone Else", "someone@example.org"))
    git(repo, "merge", "--quiet", "--no-ff", "-m", "Merged the base feature.", "°base/feature", date=f"{upstream.clock + 30} +0000")
    upstream.clock += 60
    return upstream
# end def


def run_quietly(values: dict[str, str], **options: bool) -> object:
    with redirect_stdout(io.StringIO()):
        return sync.run(config_module.load_config(values), sync.RunOptions(**options), log=lambda message: None)
    # end with
# end def


def fork_refs(target: Path) -> dict[str, str]:
    output = git(target, "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads", "refs/tags")
    return dict(line.split(" ", 1) for line in output.splitlines())
# end def


class RewriteTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.upstream = build_upstream(self.root / "upstream")
        self.root_sha = git(self.upstream.repo, "rev-list", "--max-parents=0", "HEAD")
    # end def

    def tearDown(self) -> None:
        self.tmp.cleanup()
    # end def

    def test_full_rewrite(self) -> None:
        target = self.root / "fork"
        run_quietly(settings(target, self.upstream.repo))
        self.assertEqual(set(fork_refs(target)), {"refs/heads/stem", "refs/heads/°stem/feature"})
        self.assertEqual(git(target, "rev-list", "--max-parents=0", "stem"), self.root_sha)
        self.assertEqual(git(target, "symbolic-ref", "HEAD"), "refs/heads/stem")
        identities = set(git(target, "log", "--format=%an <%ae>|%cn <%ce>", "stem").splitlines())
        self.assertEqual(identities, {
            "New Person <new.person@new.example>|New Person <new.person@new.example>",
            "Someone Else <someone@example.org>|Someone Else <someone@example.org>",
            "Empty Bot <empty-bot@example.com>|Empty Bot <empty-bot@example.com>",
        })
        self.assertEqual(git(target, "log", "-1", "--format=%s", "stem^2"), "[stem] feature: Added a feature.")
        self.assertEqual(git(target, "log", "-1", "--format=%ad", "--date=raw", "stem^2"), git(self.upstream.repo, "log", "-1", "--format=%ad", "--date=raw", "base^2"))
        self.assertEqual(len(git(target, "rev-list", "--merges", "stem").splitlines()), 1)
        self.assertEqual((target / "°stem" / "tool.py").read_text(), 'URL = "https://github.com/bob-carol/stem.git"  # see install-stem\n')
        self.assertEqual((target / "docs" / "readme.md").read_text(), "Run `git merge-base` in the stem repo, not a database.\n")
        self.assertEqual((target / "image.bin").read_bytes(), b"\0binary base alice\0")
        self.assertIn(b"oid sha256:base", (target / "big.mp3").read_bytes())
        self.assertEqual(os.readlink(target / "docs" / "tool-link.py"), "../°stem/tool.py")
        self.assertEqual(git(target, "status", "--porcelain"), "")
    # end def

    def test_incremental_equals_full_and_reruns_are_noops(self) -> None:
        # Rewrite an older upstream state first, through a clone that lags behind.
        lagging = self.root / "lagging"
        subprocess.run(["git", "clone", "--quiet", "--mirror", str(self.upstream.repo), str(lagging)], check=True)
        older = git(self.upstream.repo, "rev-parse", "base~2")
        git(lagging, "update-ref", "refs/heads/base", older)
        git(lagging, "update-ref", "-d", "refs/heads/°base/feature")
        stepwise = self.root / "stepwise"
        first = run_quietly(settings(stepwise, lagging))
        self.assertEqual(first.rewritten, 3)
        # Then the upstream moves on, and the update only replays the new commits.
        self.upstream.commit("[base] Later work.", {"later.txt": b"alice base\n"})
        values = settings(stepwise, self.upstream.repo)
        second = run_quietly(values)
        self.assertEqual(second.rewritten, 4)
        self.assertTrue(run_quietly(values).noop)
        full = self.root / "full"
        run_quietly(settings(full, self.upstream.repo))
        self.assertEqual(fork_refs(stepwise), fork_refs(full))
        self.assertEqual((stepwise / "later.txt").read_text(), "bob-carol stem\n")
        verified = run_quietly(values, verify=True)
        self.assertEqual(verified.mismatches, [])
    # end def

    def test_changed_settings_need_a_full_run(self) -> None:
        target = self.root / "fork"
        run_quietly(settings(target, self.upstream.repo))
        changed = settings(target, self.upstream.repo, REBRAND_NEW_NAME="trunk")
        with self.assertRaises(sync.RebrandError):
            run_quietly(changed)
        # end with
        rebuilt = run_quietly(changed, full=True)
        self.assertIn("refs/heads/trunk", fork_refs(target))
        self.assertNotIn("refs/heads/°stem/feature", fork_refs(target))
        # The renamed branch is new; the old one stays while it is checked out.
        self.assertEqual(rebuilt.skipped, ["refs/heads/stem"])
    # end def

    def add_fork_commit(self, target: Path) -> str:
        (target / "fork.env").write_text("FORK=1 base alice\n")
        git(target, "add", "fork.env")
        git(target, "commit", "--quiet", "-m", "Added the fork's own env, base alice.", identity=FORK_IDENTITY, date="1800000000 +0200")
        return git(target, "rev-parse", "HEAD")
    # end def

    def assert_fork_commit_on_top(self, target: Path, branch: str, fork_commit: str) -> None:
        self.assertEqual(git(target, "log", "-1", "--format=%an <%ae>|%cn <%ce>|%ad|%B", "--date=raw", branch), git(target, "log", "-1", "--format=%an <%ae>|%cn <%ce>|%ad|%B", "--date=raw", fork_commit))
        self.assertEqual(git(target, "show", f"{branch}:fork.env"), "FORK=1 base alice")
    # end def

    def test_fork_only_commits_are_replayed_onto_the_new_tip(self) -> None:
        target = self.root / "fork"
        values = settings(target, self.upstream.repo)
        run_quietly(values)
        fork_commit = self.add_fork_commit(target)
        self.assertTrue(run_quietly(values).noop)
        self.upstream.commit("[base] More.", {"more.txt": b"more base\n"})
        result = run_quietly(values)
        self.assertEqual(result.skipped, [])
        self.assert_fork_commit_on_top(target, "stem", fork_commit)
        # The fork commit sits directly on the new rewritten tip, and the work tree followed.
        state_tip = dict(line.split(" ", 1) for line in git(target, "show", f"{state_module.STATE_REF}:commit-map").splitlines())
        self.assertEqual(git(target, "rev-parse", "stem~1"), state_tip[git(self.upstream.repo, "rev-parse", "base")])
        self.assertEqual((target / "more.txt").read_text(), "more stem\n")
        self.assertEqual(git(target, "status", "--porcelain"), "")
        self.assertTrue(run_quietly(values).noop)
        # A rebuild with changed rules keeps it too.
        changed = settings(target, self.upstream.repo, REBRAND_NEW_OWNER="dave")
        rebuilt = run_quietly(changed, full=True, force=True)
        self.assertEqual(rebuilt.skipped, [])
        self.assert_fork_commit_on_top(target, "stem", fork_commit)
        self.assertEqual((target / "°stem" / "tool.py").read_text(), 'URL = "https://github.com/dave/stem.git"   # see install-stem\n')
    # end def

    def test_unrelated_branch_is_left_alone(self) -> None:
        target = self.root / "fork"
        run_quietly(settings(target, self.upstream.repo))
        git(target, "checkout", "--quiet", "--orphan", "elsewhere")
        git(target, "commit", "--quiet", "--allow-empty", "-m", "unrelated work")
        git(target, "branch", "--quiet", "--force", "°stem/feature", "elsewhere")
        self.upstream.commit("[base] More.", {"more.txt": b"more\n"})
        result = run_quietly(settings(target, self.upstream.repo))
        self.assertEqual(result.skipped, ["refs/heads/°stem/feature"])
        self.assertEqual(git(target, "log", "-1", "--format=%s", "°stem/feature"), "unrelated work")
    # end def

    def test_refuses_to_run_from_the_fork_work_tree(self) -> None:
        target = self.root / "fork"
        git_dir = target / ".git"
        with self.assertRaises(sync.RebrandError):
            sync.assert_outside_work_tree(target / "scripts" / "rebrand-fork.py", target, git_dir)
        # end with
        sync.assert_outside_work_tree(git_dir / "rebrand" / "runner" / "rebrand-fork.py", target, git_dir)
        sync.assert_outside_work_tree(self.root / "elsewhere" / "rebrand-fork.py", target, git_dir)
    # end def

    def test_state_ref_holds_the_mapping(self) -> None:
        target = self.root / "fork"
        run_quietly(settings(target, self.upstream.repo))
        commit_map = git(target, "show", f"{state_module.STATE_REF}:commit-map").splitlines()
        self.assertEqual(len(commit_map), int(git(self.upstream.repo, "rev-list", "--count", "--all")))
        self.assertIn(f"{self.root_sha} {self.root_sha}", commit_map)
    # end def
# end class


if __name__ == "__main__":
    unittest.main()
# end if
