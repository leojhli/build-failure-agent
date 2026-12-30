"""Read-only access to a checked-out repository.

There is no method here that writes, runs project code or uses the network. Paths and
patterns come from a model that has read untrusted text, so each is checked.
"""

from __future__ import annotations

import fnmatch
import os
import re
import subprocess
from collections.abc import Iterator
from pathlib import Path, PurePosixPath

import regex

from .redact import redact

SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".tox", ".mypy_cache"}
MAX_FILE_BYTES = 2_000_000
MAX_OUTPUT_CHARS = 30_000
_SHA = re.compile(r"^[0-9a-f]{4,64}$")


class ToolError(Exception):
    """A problem the model can correct. The message is sent back to it."""


def clip(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "\n[... output cut here; ask for a narrower range ...]"


class Workspace:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve(strict=True)

    def resolve(self, path: str) -> Path:
        """Map a repository path to a real one, refusing anything outside the repository."""
        cleaned = path.replace("\\", "/")
        pure = PurePosixPath(cleaned)
        if "\0" in path or ":" in path or pure.is_absolute() or ".." in pure.parts:
            raise ToolError(f"{path!r} is not a path inside the repository")
        full = (self.root / pure).resolve()
        if not full.is_relative_to(self.root):
            raise ToolError(f"{path!r} leads outside the repository")
        # Checked after resolving, so neither a link nor different casing reaches .git.
        if any(part.lower() == ".git" for part in full.relative_to(self.root).parts):
            raise ToolError("the .git directory is not readable")
        return full

    def read_text(self, path: str) -> str:
        full = self.resolve(path)
        if not full.is_file():
            raise ToolError(f"there is no file {path!r}")
        if full.stat().st_size > MAX_FILE_BYTES:
            raise ToolError(f"{path!r} is too large to read")
        data = full.read_bytes()
        if b"\0" in data[:8000]:
            raise ToolError(f"{path!r} is a binary file")
        return data.decode("utf-8", errors="replace")

    def _files(self, path: str) -> Iterator[str]:
        start = self.resolve(path)
        if start.is_file():
            yield start.relative_to(self.root).as_posix()
            return
        if not start.is_dir():
            raise ToolError(f"there is no directory {path!r}")
        for folder, dirs, names in os.walk(start, followlinks=False):
            dirs[:] = sorted(d for d in dirs if d.lower() not in SKIP_DIRS)
            for name in sorted(names):
                full = Path(folder, name)
                if not full.is_symlink():
                    yield full.relative_to(self.root).as_posix()

    # Tools offered to the model

    def list_files(self, path: str = ".", glob: str = "*") -> str:
        found = []
        for name in self._files(path):
            if fnmatch.fnmatch(name, glob) or fnmatch.fnmatch(name.rsplit("/", 1)[-1], glob):
                found.append(name)
                if len(found) == 400:
                    found.append("[... more files not shown; narrow the path or glob ...]")
                    break
        return "\n".join(found) or "no files match"

    def read_file(self, path: str, start_line: int = 1, end_line: int | None = None) -> str:
        lines = redact(self.read_text(path)).splitlines()
        start = max(1, start_line)
        end = min(len(lines), end_line if end_line is not None else start + 399, start + 399)
        if start > len(lines):
            return f"{path} has {len(lines)} lines"
        body = "\n".join(f"{n}: {lines[n - 1][:1000]}" for n in range(start, end + 1))
        return clip(f"{path} (lines {start}-{end} of {len(lines)})\n{body}")

    def search_code(
        self, pattern: str, path: str = ".", glob: str = "*", ignore_case: bool = False
    ) -> str:
        try:
            compiled = regex.compile(pattern, regex.IGNORECASE if ignore_case else 0)
        except regex.error as error:
            raise ToolError(f"invalid regular expression: {error}") from None
        hits: list[str] = []
        for name in self._files(path):
            if not (fnmatch.fnmatch(name, glob) or fnmatch.fnmatch(name.rsplit("/", 1)[-1], glob)):
                continue
            try:
                text = redact(self.read_text(name))
            except ToolError:
                continue
            for number, line in enumerate(text.splitlines(), 1):
                try:
                    if not compiled.search(line, timeout=2.0):
                        continue
                except TimeoutError:
                    raise ToolError("the regular expression took too long; simplify it") from None
                hits.append(f"{name}:{number}: {line.strip()[:300]}")
                if len(hits) == 80:
                    return "\n".join(hits) + "\n[... more matches not shown ...]"
        return "\n".join(hits) or "no matches"

    def recent_commits(self, limit: int = 10, path: str | None = None) -> str:
        args = ["log", f"--max-count={min(max(limit, 1), 30)}", "--stat=100", "--no-color"]
        args.append("--format=commit %h (%ad)%n    %s")
        return self._git([*args, "--date=short", *self._pathspec(path)])

    def show_commit(self, sha: str, path: str | None = None) -> str:
        if not _SHA.match(sha):
            raise ToolError("sha must be 4 to 64 lowercase hexadecimal characters")
        args = ["show", "--no-color", "--no-ext-diff", "--no-textconv", "--format=commit %h%n%n%B"]
        return self._git([*args, sha, *self._pathspec(path)])

    def _pathspec(self, path: str | None) -> list[str]:
        if not path:
            return ["--"]
        relative = self.resolve(path).relative_to(self.root).as_posix()
        return ["--", f":(literal){relative}"]

    def _git(self, args: list[str]) -> str:
        # A minimal environment: no credentials, no user configuration, no lazy network fetch.
        env = {k: v for k, v in os.environ.items() if k.upper() in {"PATH", "SYSTEMROOT", "TEMP"}}
        env |= {
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_OPTIONAL_LOCKS": "0",
            "GIT_NO_LAZY_FETCH": "1",
            # Stop git from finding a repository above the workspace.
            "GIT_CEILING_DIRECTORIES": str(self.root.parent),
        }
        command = ["git", "--no-pager", "-c", "safe.directory=*", "-c", "core.fsmonitor=false"]
        command += ["-c", "core.hooksPath=" + os.devnull, "-C", str(self.root), *args]
        try:
            done = subprocess.run(command, env=env, capture_output=True, timeout=30, check=False)
        except subprocess.TimeoutExpired:
            raise ToolError("git took too long") from None
        except FileNotFoundError:
            raise ToolError("git is not installed") from None
        if done.returncode != 0:
            message = done.stderr.decode("utf-8", errors="replace").strip()
            raise ToolError(f"git failed: {message[:300]}")
        return clip(redact(done.stdout.decode("utf-8", errors="replace"))) or "no output"
