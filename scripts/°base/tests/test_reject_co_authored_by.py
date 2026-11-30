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

    def test_accepts_a_clean_message(self) -> None:
        self.assertEqual(self.run_hook("Subject\n\nCo-authored-by: Someone\n"), (0, ""))

    def test_removes_the_final_trailer_block(self) -> None:
        check = hook.check_message(f"Subject\n\nBody.\n\n{AUTHOR}\n{SESSION}\n")

        self.assertEqual(check["removed"], [AUTHOR, SESSION])
        self.assertEqual(check["message"], "Subject\n\nBody.\n")
        self.assertEqual(check["remaining"], [])
        self.assertEqual(check["rejection"], hook.REJECTION)
        self.assertEqual(self.run_hook(check["message"]), (0, ""))

    def test_keeps_the_other_lines_and_one_separator(self) -> None:
        check = hook.check_message(f"Subject\n\nBody.\n\n{SESSION}\n\nDeleted Memory: note.md\n")

        self.assertEqual(check["message"], "Subject\n\nBody.\n\nDeleted Memory: note.md\n")

    def test_keeps_neighbouring_trailers(self) -> None:
        check = hook.check_message(f"Subject\n\nReviewed-by: Someone\n{SESSION}\nRefs: #1\n")

        self.assertEqual(check["message"], "Subject\n\nReviewed-by: Someone\nRefs: #1\n")

    def test_mention_in_the_text_remains(self) -> None:
        message = f"Subject\n\nRejects the Claude-Session trailer.\n\n{AUTHOR}\n"

        check = hook.check_message(message)

        self.assertEqual(check["removed"], [AUTHOR])
        self.assertEqual(check["remaining"], ["Claude-Session"])

    def test_subject_line_stays(self) -> None:
        check = hook.check_message(f"{AUTHOR}\n")

        self.assertEqual((check["removed"], check["message"]), ([], f"{AUTHOR}\n"))
        self.assertEqual(check["remaining"], ["Co-Authored-By"])

    def test_clean_message_stays_unchanged(self) -> None:
        check = hook.check_message("Subject\n\n\n\nBody.\n\n")

        self.assertEqual((check["removed"], check["message"]), ([], "Subject\n\n\n\nBody.\n\n"))


if __name__ == "__main__":
    unittest.main()
