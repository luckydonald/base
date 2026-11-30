"""The trailer hook rejects messages, and reports which lines can be removed."""

from __future__ import annotations

import importlib.util
import tempfile
import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "°base" / "git" / "hooks" / "commit" / "reject_co_authored_by.py"

spec = importlib.util.spec_from_file_location("reject_co_authored_by", SCRIPT)
assert spec is not None and spec.loader is not None
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)

SESSION = "Claude-Session: https://claude.ai/code/session_1"
AUTHOR = "Co-Authored-By: Claude <noreply@anthropic.com>"


class RejectTrailerTests(unittest.TestCase):
    def run_hook(self, message: str) -> tuple[int, str]:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "COMMIT_EDITMSG"
            path.write_text(message, encoding="utf-8")
            errors = StringIO()
            with redirect_stderr(errors):
                code = hook.main([str(path)])
        return code, errors.getvalue()

    def test_rejects_a_trailer_with_its_name(self) -> None:
        code, errors = self.run_hook(f"Subject\n\n{SESSION}\n")

        self.assertEqual(code, 1)
        self.assertEqual(errors, hook.REJECTION + "Claude-Session\n")

    def assert_accepted(self, message: str) -> None:
        self.assertEqual(self.run_hook(message), (0, ""))
        check = hook.check_message(message)
        self.assertEqual((check["removed"], check["message"], check["remaining"]), ([], message, []))

    def assert_cleaned(self, message: str, removed: list[str], cleaned: str) -> None:
        self.assertEqual(self.run_hook(message)[0], 1)
        check = hook.check_message(message)
        self.assertEqual((check["removed"], check["message"], check["remaining"]), (removed, cleaned, []))
        self.assertEqual(check["rejection"], hook.REJECTION)
        self.assert_accepted(cleaned)

    def test_accepts_a_clean_message(self) -> None:
        self.assert_accepted("Subject\n\nCo-authored-by: Someone\n")
        self.assert_accepted("Subject\n\n\n\nBody.\n\n")

    def test_accepts_a_mention_in_the_text(self) -> None:
        self.assert_accepted("Subject\n\nRejects the Claude-Session and Co-Authored-By trailers.\n")
        self.assert_accepted("Reject Co-Authored-By: lines\n")

    def test_accepts_a_line_which_is_no_trailer(self) -> None:
        self.assert_accepted(f"{AUTHOR}\n")
        self.assert_accepted(f"Subject\n{AUTHOR}\n")
        self.assert_accepted(f"Subject\n\nThe line looks like this:\n{SESSION}\n")
        self.assert_accepted(f"Subject\n\n{SESSION}\n\nIs what Claude appends.\n")
        self.assert_accepted(f"Subject\n\nAn example:\n\n    {SESSION}\n")

    def test_removes_the_final_trailer_block(self) -> None:
        self.assert_cleaned(f"Subject\n\nBody.\n\n{AUTHOR}\n{SESSION}\n", [AUTHOR, SESSION], "Subject\n\nBody.\n")

    def test_keeps_a_mention_next_to_a_trailer(self) -> None:
        text = "Subject\n\nRejects the Claude-Session trailer.\n"

        self.assert_cleaned(f"{text}\n{AUTHOR}\n", [AUTHOR], text)

    def test_keeps_neighbouring_trailers(self) -> None:
        self.assert_cleaned(
            f"Subject\n\nReviewed-by: Someone\n{SESSION}\nRefs: #1\n",
            [SESSION],
            "Subject\n\nReviewed-by: Someone\nRefs: #1\n",
        )

    def test_removes_the_continuation_of_a_trailer(self) -> None:
        self.assert_cleaned(
            "Subject\n\nCo-Authored-By: Claude\n  <noreply@anthropic.com>\nRefs: #1\n",
            ["Co-Authored-By: Claude", "  <noreply@anthropic.com>"],
            "Subject\n\nRefs: #1\n",
        )

    def test_finds_trailers_in_a_block_git_recognises_by_its_sign_off(self) -> None:
        self.assert_cleaned(
            f"Subject\n\nSome text.\nSigned-off-by: Someone <a@example.com>\n{SESSION}\n",
            [SESSION],
            "Subject\n\nSome text.\nSigned-off-by: Someone <a@example.com>\n",
        )

    def test_finds_trailers_in_separate_final_paragraphs(self) -> None:
        self.assert_cleaned(f"Subject\n\n{AUTHOR}\n\n{SESSION}\n", [AUTHOR, SESSION], "Subject\n")

    def test_memory_markers_do_not_hide_a_trailer(self) -> None:
        self.assert_cleaned(
            f"Subject\n\nBody.\n\n{SESSION}\n\nDeleted Memory: note.md\n",
            [SESSION],
            "Subject\n\nBody.\n\nDeleted Memory: note.md\n",
        )

    def test_comments_do_not_hide_a_trailer(self) -> None:
        self.assert_cleaned(
            f"Subject\n\n{SESSION}\n\n# Conflicts:\n#\tshared.txt\n",
            [SESSION],
            "Subject\n\n# Conflicts:\n#\tshared.txt\n",
        )

    def test_uses_the_marker_prefix_of_the_memory_hook(self) -> None:
        self.assertIn(f'MARKER_PREFIX = "{hook.MARKER_PREFIX}"', SCRIPT.with_name("require_memory_delete_marker.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
