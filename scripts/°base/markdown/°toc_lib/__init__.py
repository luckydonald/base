"""Write and update a table of contents in Markdown text, with links which match GitHub's headline anchors.

Standard library only and without newer syntax, because the hooks import this with whatever `python3` they get.
"""
from .toc import TocError, split_toc, update_toc

__all__ = ["TocError", "split_toc", "update_toc"]
