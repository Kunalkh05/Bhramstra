"""Project-root-bounded @path completion for the conversation composer."""

import os
from pathlib import Path
import re
from typing import Iterable

from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.document import Document

from brahmastra.application.use_cases.context_use_cases import (
    BLOCKED_PARTS,
    BLOCKED_SUFFIXES,
    is_sensitive_filename,
)


MAX_PATH_SUGGESTIONS = 80
IGNORED_PARTS = {
    ".git", ".brahmastra", ".venv", "venv", "node_modules", "__pycache__",
    ".next", "dist", "build", "target", ".aws", ".ssh", ".secrets",
    "credentials", "secrets",
}
HIDDEN_IGNORED_PARTS = IGNORED_PARTS | BLOCKED_PARTS


class ProjectPathCompleter(Completer):
    """Offer immediate children of the path currently being typed after @."""

    def __init__(self, project_root: Path):
        self.root = project_root.resolve()

    def _suggestions(self, fragment: str) -> Iterable[tuple[str, bool]]:
        # Keep completion relative to the active project. Spaces are accepted by
        # the attachment parser when quoted, but are not inserted ambiguously.
        if fragment.startswith(("/", "~")) or "\\" in fragment:
            return
        parent_text, _, name_prefix = fragment.rpartition("/")
        parent = (self.root / parent_text).resolve()
        try:
            parent.relative_to(self.root)
        except ValueError:
            return
        if not parent.is_dir():
            return
        try:
            entries = sorted(os.scandir(parent), key=lambda entry: entry.name.casefold())
        except OSError:
            return
        count = 0
        for entry in entries:
            if not entry.name.casefold().startswith(name_prefix.casefold()):
                continue
            if (
                any(part.casefold() in HIDDEN_IGNORED_PARTS for part in Path(entry.name).parts)
                or is_sensitive_filename(entry.name)
            ):
                continue
            if entry.is_symlink():
                continue
            try:
                is_directory = entry.is_dir(follow_symlinks=False)
                is_file = entry.is_file(follow_symlinks=False)
            except OSError:
                continue
            if not is_directory and not is_file:
                continue
            if is_file and Path(entry.name).suffix.casefold() in BLOCKED_SUFFIXES:
                continue
            if any(char.isspace() for char in entry.name):
                continue
            path = f"{parent_text}/{entry.name}" if parent_text else entry.name
            yield (path + ("/" if is_directory else ""), is_directory)
            count += 1
            if count >= MAX_PATH_SUGGESTIONS:
                return

    def get_completions(self, document: Document, complete_event):
        before_cursor = document.text_before_cursor
        match = re.search(r"(?<!\S)@([^\s]*)$", before_cursor)
        if not match:
            return
        fragment = match.group(1)
        for value, is_directory in self._suggestions(fragment):
            kind = "directory" if is_directory else "file"
            yield Completion(
                text=value,
                start_position=-len(fragment),
                display=f"@{value}",
                display_meta=kind,
            )
