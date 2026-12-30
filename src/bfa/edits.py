"""Suggested fixes, expressed as exact text replacements.

Models miscount the line numbers in unified diffs, so the model gives the text to replace
and the diff is worked out here. Nothing in this module writes to the repository.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from pathlib import Path

from .workspace import ToolError, Workspace

MAX_EDITS = 12
MAX_EDIT_CHARS = 20_000
_TEST_PATH = re.compile(
    r"(^|/)(tests?|__tests__|spec)/|(^|/)(test_|conftest)|[._]test\.|\.spec\.", re.I
)


@dataclass(frozen=True)
class Edit:
    path: str
    old_text: str
    new_text: str


def preview(workspace: Workspace, edits: list[Edit]) -> dict[str, tuple[str, str]]:
    """{path: (before, after)}. Raises ToolError if an edit does not apply cleanly."""
    if len(edits) > MAX_EDITS:
        raise ToolError(f"a fix may have at most {MAX_EDITS} edits")
    result: dict[str, tuple[str, str]] = {}
    for number, edit in enumerate(edits, 1):
        where = f"edit {number} ({edit.path})"
        if len(edit.old_text) + len(edit.new_text) > MAX_EDIT_CHARS:
            raise ToolError(f"{where} is too large")
        full = workspace.resolve(edit.path)
        path = full.relative_to(workspace.root).as_posix()
        if path in result:
            before, current = result[path]
        elif full.exists():
            before = current = workspace.read_text(path)
            if "\ufffd" in before:
                raise ToolError(f"{where}: the file is not valid UTF-8")
        else:
            if edit.old_text:
                raise ToolError(f"{where}: there is no such file; use an empty old_text to add it")
            result[path] = ("", edit.new_text)
            continue
        old, new = edit.old_text, edit.new_text
        if "\r\n" in current:
            old, new = (t.replace("\r\n", "\n").replace("\n", "\r\n") for t in (old, new))
        if not old:
            raise ToolError(f"{where}: old_text is empty but the file exists")
        count = current.count(old)
        if count != 1:
            raise ToolError(
                f"{where}: old_text occurs {count} times, it must occur exactly once. Copy it "
                "from read_file without line numbers, with enough lines around it to be unique."
            )
        if old == new:
            raise ToolError(f"{where} changes nothing")
        result[path] = (before, current.replace(old, new))
    return result


def unified_diff(changes: dict[str, tuple[str, str]]) -> str:
    parts: list[str] = []
    for path, (before, after) in sorted(changes.items()):
        source = f"a/{path}" if before else "/dev/null"
        old, new = before.splitlines(keepends=True), after.splitlines(keepends=True)
        for line in difflib.unified_diff(old, new, source, f"b/{path}"):
            parts.append(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n")
    return "".join(parts).replace("\r\n", "\n")


def write_changes(copy_root: Path, changes: dict[str, tuple[str, str]]) -> None:
    """Apply to a throwaway copy. Callers must never pass the real checkout."""
    target = Workspace(copy_root)
    for path, (_, after) in changes.items():
        full = target.resolve(path)
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_bytes(after.encode("utf-8"))


def warnings(paths: list[str]) -> list[str]:
    """Things a reviewer should know: an edit to a test can turn a build green dishonestly."""
    notes = []
    if any(_TEST_PATH.search(p) for p in paths):
        notes.append("This fix changes test files. Check that it corrects them, not weakens them.")
    if any(p.startswith(".github/") for p in paths):
        notes.append("This fix changes a workflow file.")
    return notes
