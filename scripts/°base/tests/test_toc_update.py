"""Tests for the Markdown table of contents library and `scripts/toc_update.py`."""
from __future__ import annotations

import importlib
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "toc_update.py"
sys.path.insert(0, str(ROOT / "scripts" / "°base" / "markdown"))

toc = importlib.import_module("°toc_lib.toc")
update_toc = toc.update_toc

# Headline source and the anchor GitHub made of it, in document order.
# Recorded on 2026-12-28 from `POST https://api.github.com/markdown`; the numbering depends on the order.
GITHUB_ANCHORS: list[tuple[str, str]] = [
    ("# Top `code_x` & more", "top-code_x--more"),
    ("## Größe, Übung: Straße!", "größe-übung-straße"),
    ("## Same", "same"),
    ("## Same", "same-1"),
    ("## Same-1", "same-1-1"),
    ("## Same", "same-2"),
    ("## Phase 1 (done)", "phase-1-done"),
    ("## Phase 1 (done)", "phase-1-done-1"),
    ("## C++ / C# — dash", "c--c--dash"),
    ("## snake_case and _emph_ and __init__.py", "snake_case-and-emph-and-initpy"),
    ("## `__init__.py` file", "__init__py-file"),
    ("## [Link text](https://example.org/a_b) here", "link-text-here"),
    ("## ![alt](https://example.org/a.png) Image", "-image"),
    ("## :tada: Party", "tada-party"),
    ("## 🎉 Party", "-party"),
    ("## ⚠️ Warn", "\ufe0f-warn"),
    ("## A &amp; B &copy; C", "a--b--c"),
    ("## x² ½ Ⅷ Ⓐ", "x--ⅷ-ⓐ"),
    ("## a  b   double", "a--b---double"),
    ("## <kbd>K</kbd> key <!-- hid -->", "k-key-"),
    ("## Trailing hashes ##", "trailing-hashes"),
    ("## `<tag>` in code", "tag-in-code"),
    ("## Escaped \\_x\\_ \\# y", "escaped-_x_--y"),
    ("## 日本語 テスト", "日本語-テスト"),
    ("## İstanbul ẞ", "i̇stanbul-ß"),
    ("## https://example.org/x_y", "httpsexampleorgx_y"),
    ("## [ref][r] and [r]", "ref-and-r"),
    ("## [x] task", "x-task"),
    ("Setext *one*\n===", "setext-one"),
    ("text\nmulti line\n---", "textmulti-line"),
    ("## e\u0301 nfd é", "e\u0301-nfd-é"),
    ("## a\ttab", "atab"),
    ("## Same 2", "same-2-1"),
    ("## **bold**text_ _x", "boldtext_-_x"),
    ("## ~~gone~~ $x$ @nobody #1", "gone-x-nobody-1"),
]


def links(text: str) -> list[str]:
    """The anchors of the ToC entries."""
    block = text.split("<!-- ToC -->\n", 1)[1].split("<!-- end ToC -->", 1)[0]
    return re.findall(r"^ *- \[.*\]\(#(.*)\)$", block, re.MULTILINE)


class UpdateTocTests(unittest.TestCase):
    def assert_stable(self, text: str) -> str:
        """Update the ToC and make sure that a second run changes nothing."""
        updated = update_toc(text)
        self.assertEqual(update_toc(updated), updated)
        return updated

    def test_writes_toc_with_its_own_headline_on_the_first_run(self) -> None:
        self.assertEqual(self.assert_stable("# Plan\n\nIntro.\n\n## Step 1\n\n### Detail\n\n## Step 2\n"), (
            "# Plan\n\n"
            "###### Table of Content\n<!-- ToC -->\n\n"
            "- [Plan](#plan)\n"
            "  - [Table of Content](#table-of-content)\n"
            "  - [Step 1](#step-1)\n"
            "    - [Detail](#detail)\n"
            "  - [Step 2](#step-2)\n"
            "\n<!-- end ToC -->\n\n"
            "Intro.\n\n## Step 1\n\n### Detail\n\n## Step 2\n"
        ))

    def test_replaces_the_old_toc(self) -> None:
        first = update_toc("# Plan\n\n## Old\n\nText.\n")
        renamed = self.assert_stable(first.replace("## Old", "## New (done)"))
        self.assertEqual(renamed, update_toc("# Plan\n\n## New (done)\n\nText.\n"))
        self.assertEqual(renamed.count("Table of Content"), 2)
        self.assertNotIn("Old", renamed)

    def test_replaces_a_toc_without_its_headline_and_keeps_its_place(self) -> None:
        updated = self.assert_stable("# A\n\nIntro.\n\n<!-- ToC -->\nstale\n<!-- end ToC -->\n\n## B\n")
        self.assertTrue(updated.startswith("# A\n\nIntro.\n\n###### Table of Content\n<!-- ToC -->\n"))
        self.assertNotIn("stale", updated)

    def test_anchors_match_github(self) -> None:
        source = "\n\n".join(headline for headline, _ in GITHUB_ANCHORS) + "\n\n[r]: https://example.org\n"
        expected = [anchor for _, anchor in GITHUB_ANCHORS]
        expected.insert(1, "table-of-content")
        self.assertEqual(links(self.assert_stable(source)), expected)

    def test_second_headline_of_the_same_name_as_the_toc(self) -> None:
        updated = self.assert_stable("# A\n\n## Table of Content\n")
        self.assertEqual(links(updated), ["a", "table-of-content", "table-of-content-1"])

    def test_ignores_everything_which_is_no_headline(self) -> None:
        cases = {
            "backtick fence": "```sh\n# no\n```",
            "tilde fence with backticks inside": "~~~\n```\n# no\n~~~",
            "longer fence": "````md\n```\n# no\n```\n# no\n````",
            "indented fence": "  ```\n# no\n  ```",
            "fence in a list item": "- ```sh\n  # no\n  ```",
            "fence in a quote": "> ```sh\n> # no\n> ```",
            "indented code": "    # no",
            "comment": "<!--\n# no\n-->",
            "pre": "<pre>\n\n# no\n</pre>",
            "details without blank line": "<details>\n# no\n</details>",
            "no space": "#no",
            "seven hashes": "####### no",
            "rule after a list": "- no\n---",
            "table": "| no |\n|----|\n| no |",
        }
        for name, block in cases.items():
            with self.subTest(name):
                self.assertEqual(links(self.assert_stable(f"# A\n\n{block}\n\n## B\n")), ["a", "table-of-content", "b"])

    def test_ignores_front_matter(self) -> None:
        updated = self.assert_stable("---\nname: x\n# no\n---\n\n# A\n")
        self.assertTrue(updated.startswith("---\nname: x\n# no\n---\n\n# A\n\n###### Table of Content\n"))
        self.assertEqual(links(updated), ["a", "table-of-content"])

    def test_headlines_without_entry_still_count_for_the_numbering(self) -> None:
        updated = self.assert_stable("# A\n\n> ## B\n\n- ## B\n\n<h2>B</h2>\n\n## B\n")
        self.assertEqual(links(updated), ["a", "table-of-content", "b-3"])

    def test_markers_in_a_code_block_are_no_toc(self) -> None:
        example = "```md\n<!-- ToC -->\nkeep\n<!-- end ToC -->\n```\n"
        self.assertTrue(self.assert_stable(f"# A\n\n{example}").endswith(example))

    def test_unpaired_markers_are_an_error(self) -> None:
        for markers in (
            "<!-- ToC -->", "<!-- end ToC -->", "<!-- end ToC -->\n<!-- ToC -->",
            "<!-- ToC -->\n<!-- ToC -->\n<!-- end ToC -->",
        ):
            with self.subTest(markers), self.assertRaises(toc.TocError):
                update_toc(f"# A\n\n{markers}\n\n## B\n")

    def test_split_leaves_out_the_toc_and_its_headline(self) -> None:
        self.assertIsNone(toc.split_toc("# A\n\n## B\n"))
        self.assertEqual(toc.split_toc(update_toc("# A\n\n## B\n")), ("# A\n", "\n## B\n"))

    def test_text_without_headline_stays_unchanged(self) -> None:
        for text in ("", "Only text.\n", "```\n# no\n```\n"):
            with self.subTest(text):
                self.assertEqual(update_toc(text), text)

    def test_keeps_line_ends(self) -> None:
        updated = self.assert_stable("# A\r\n\r\n## B\r\n")
        self.assertNotRegex(updated, r"(?<!\r)\n")
        self.assertEqual(updated.replace("\r\n", "\n"), update_toc("# A\n\n## B\n"))
        self.assertFalse(self.assert_stable("# A").endswith("\n"))
        self.assertTrue(self.assert_stable("\ufeff# A\n").startswith("\ufeff# A\n"))


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = self.directory / "any file.md"
        self.file.write_text("# A\n\n## B\n", encoding="utf-8")

    def run_script(self, *args: str | Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], text=True, capture_output=True, timeout=20)

    def test_updates_a_file_through_the_link(self) -> None:
        result = self.run_script(self.file)
        self.assertEqual((result.returncode, result.stdout), (0, f"{self.file}: updated\n"), result.stderr)
        self.assertEqual(links(self.file.read_text(encoding="utf-8")), ["a", "table-of-content", "b"])
        self.assertEqual(self.run_script(self.file).stdout, f"{self.file}: unchanged\n")

    def test_check_writes_nothing(self) -> None:
        self.assertEqual(self.run_script("--check", self.file).returncode, 1)
        self.assertEqual(self.file.read_text(encoding="utf-8"), "# A\n\n## B\n")
        self.run_script(self.file)
        self.assertEqual(self.run_script("--check", self.file).returncode, 0)

    def test_bad_file_is_reported_and_the_others_are_updated(self) -> None:
        broken = self.directory / "broken.md"
        broken.write_text("# A\n\n<!-- ToC -->\n", encoding="utf-8")
        result = self.run_script(broken, self.directory / "missing.md", self.file)
        self.assertEqual(result.returncode, 2)
        self.assertIn("found `<!-- ToC -->` in line 3", result.stderr)
        self.assertEqual(broken.read_text(encoding="utf-8"), "# A\n\n<!-- ToC -->\n")
        self.assertIn("<!-- ToC -->", self.file.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
