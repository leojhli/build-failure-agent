"""Build a repository for a case, run its workflow for real, and keep the log it produces."""

from __future__ import annotations

import difflib
import os
import re
import shlex
import shutil
import subprocess
import sys
import zlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import yaml

from .cases import NOISE, Case

PROJECTS = Path(__file__).parent / "projects"
WORKFLOW = ".github/workflows/ci.yml"
START = datetime(2026, 3, 2, 9, 0, tzinfo=UTC)


@dataclass(frozen=True)
class Build:
    """What the agent is given, and the lines where the bug really is."""

    root: Path
    log: str
    change: str
    bug_lines: tuple[int, ...]


def materialize(case: Case, root: Path) -> Build:
    """Create the repository with its history. The working tree ends up holding the bug."""
    _copy_project(case.project, root)
    exposing = None
    if case.latent:
        exposing = (root / case.latent).read_bytes()
        (root / case.latent).unlink()
        _plant(case, root)
    commits = [("Initial version", _snapshot(root))]
    noise = NOISE[case.project]
    # Spread bugs over the commits, in a way that is the same on every run.
    chosen = zlib.crc32(case.id.encode()) % len(noise)
    for number, (message, file, old, new) in enumerate(noise):
        _replace(root, file, old, new)
        if number == chosen:
            if exposing is not None:
                (root / case.latent).write_bytes(exposing)
                message = "Add more tests"
            else:
                _plant(case, root)
            message = case.note or message
        commits.append((message, _snapshot(root)))
    _write_history(root, commits)

    change = _git(root, "diff", "--no-color", f"HEAD~{len(noise)}", "HEAD")
    code, log = run_workflow(root)
    if code == 0:
        raise AssertionError(f"{case.id}: the build passed, so the bug does nothing")
    return Build(root, log, change, _bug_lines(case, root))


def healthy(project: str, root: Path) -> None:
    """The project with its harmless changes and no bug."""
    _copy_project(project, root)
    for _, file, old, new in NOISE[project]:
        _replace(root, file, old, new)


def restore_tests(case: Case, root: Path) -> None:
    """Undo any edit to the tests, so that a fix cannot pass by weakening them."""
    if case.category != "test_bug":
        shutil.rmtree(root / "tests", ignore_errors=True)
        shutil.copytree(PROJECTS / case.project / "tests", root / "tests", ignore=_IGNORE)


def workflow_steps(root: Path) -> tuple[dict[str, str], list[str]]:
    job = yaml.safe_load((root / WORKFLOW).read_text(encoding="utf-8"))["jobs"]["test"]
    env = {k: str(v) for k, v in (job.get("env") or {}).items()}
    return env, [step["run"] for step in job["steps"] if "run" in step]


def run_workflow(root: Path, timeout: int = 300) -> tuple[int, str]:
    """Run each `run:` step until one fails. Returns the exit code and a GitHub-style log."""
    env, steps = workflow_steps(root)
    keep = {"PATH", "SYSTEMROOT", "TEMP", "TMP", "HOME", "USERPROFILE"}
    full_env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    full_env |= env | {"PYTHONUTF8": "1", "CI": "true"}
    full_env |= {"PYTEST_ADDOPTS": "-p no:cacheprovider", "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"}
    lines: list[str] = []
    code = 0
    for command in steps:
        lines += [f"##[group]Run {command}", command, "shell: /usr/bin/bash -e {0}"]
        lines += ["env:", *(f"  {k}: {v}" for k, v in env.items())] if env else []
        lines.append("##[endgroup]")
        if command.startswith("pip install"):
            lines.append("Requirement already satisfied: pytest")  # nothing is downloaded here
            continue
        args = shlex.split(command)
        if args[0] == "python":
            args[0] = sys.executable
        try:
            done = subprocess.run(
                args, cwd=root, env=full_env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                timeout=timeout, check=False,
            )  # fmt: skip
            code, output = done.returncode, done.stdout.decode("utf-8", errors="replace")
        except subprocess.TimeoutExpired as error:
            code, output = 124, (error.stdout or b"").decode("utf-8", errors="replace")
        lines += _like_linux(output, root).splitlines()
        if code:
            lines.append(f"##[error]Process completed with exit code {code}.")
            break
    return code, _stamp(lines)


# Helpers

_IGNORE = shutil.ignore_patterns("__pycache__", ".pytest_cache")


def _copy_project(project: str, root: Path) -> None:
    shutil.copytree(PROJECTS / project, root, ignore=_IGNORE, dirs_exist_ok=True)
    # Kept at the top of each project, so that long checkout paths still work on Windows.
    (root / WORKFLOW).parent.mkdir(parents=True)
    (root / "ci.yml").rename(root / WORKFLOW)


def _plant(case: Case, root: Path) -> None:
    for file, old, new in case.edits + case.extra:
        if old != new:
            _replace(root, file, old, new)


def _replace(root: Path, file: str, old: str, new: str) -> None:
    path = root / file
    if not old:
        path.write_text(new, encoding="utf-8", newline="\n")
        return
    text = path.read_text(encoding="utf-8")
    if text.count(old) != 1:
        raise AssertionError(f"{file}: expected exactly one {old!r}, found {text.count(old)}")
    path.write_text(text.replace(old, new), encoding="utf-8", newline="\n")


def _bug_lines(case: Case, root: Path) -> tuple[int, ...]:
    """Lines of the finished file that differ from the same file without the bug."""
    source = "ci.yml" if case.file == WORKFLOW else case.file
    fixed = (PROJECTS / case.project / source).read_text(encoding="utf-8")
    for _, file, old, new in NOISE[case.project]:
        fixed = fixed.replace(old, new) if file == case.file else fixed
    for file, old, new in case.extra:
        fixed = fixed.replace(old, new) if file == case.file else fixed
    broken = (root / case.file).read_text(encoding="utf-8")
    lines: set[int] = set()
    matcher = difflib.SequenceMatcher(None, fixed.splitlines(), broken.splitlines(), False)
    for tag, _, _, start, end in matcher.get_opcodes():
        if tag == "delete":  # nothing is left to point at, so accept the lines on either side
            lines |= {max(1, start), start + 1}
        elif tag != "equal":
            lines |= set(range(start + 1, end + 1))
    return tuple(sorted(lines))


def _snapshot(root: Path) -> dict[str, bytes]:
    files = (p for p in sorted(root.rglob("*")) if p.is_file())
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in files}


def _write_history(root: Path, commits: list[tuple[str, dict[str, bytes]]]) -> None:
    """Create all commits with one git process, which is much faster than one or two for each."""
    stream = bytearray()
    for number, (message, files) in enumerate(commits):
        when = START - timedelta(days=0 if number else 30) + timedelta(hours=number)
        text = message.encode()
        stream += f"commit refs/heads/main\nmark :{number + 1}\n".encode()
        stream += f"committer Dev <dev@example.com> {int(when.timestamp())} +0000\n".encode()
        stream += b"data %d\n%s\n" % (len(text), text)
        stream += f"from :{number}\n".encode() if number else b""
        stream += b"deleteall\n"
        for path, data in files.items():
            stream += f"M 100644 inline {path}\n".encode() + b"data %d\n%s\n" % (len(data), data)
    _git(root, "init", "--quiet", "--template=", "--initial-branch=main")
    _git(root, "fast-import", "--quiet", stdin=bytes(stream))
    _git(root, "read-tree", "HEAD")


def _git(root: Path, *args: str, stdin: bytes = b"") -> str:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env |= {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}
    command = ["git", "-c", "core.autocrlf=false", *args]
    done = subprocess.run(
        command, cwd=root, env=env, input=stdin, capture_output=True, check=True, timeout=60
    )
    return done.stdout.decode("utf-8", errors="replace")


def _like_linux(output: str, root: Path) -> str:
    """Hide this machine's folders, so that logs look the same wherever they are made."""
    home = f"/home/runner/work/{root.name}/{root.name}"
    for real, shown in [(root, home), (Path(sys.base_prefix), "/opt/python"),
                        (Path(sys.prefix), "/opt/venv")]:  # fmt: skip
        for form in {str(real), str(real.resolve()), real.as_posix()}:
            output = re.sub(re.escape(form), lambda _, s=shown: s, output, flags=re.I)  # type: ignore[misc]
    return re.sub(r"(?<=[\w/])\\(?=\w[\w\\/.-]*\.py\b)|(?<=runner/work)\\", "/", output)


def _stamp(lines: list[str]) -> str:
    out = []
    for number, line in enumerate(lines):
        moment = START + timedelta(milliseconds=37 * number)
        out.append(f"{moment:%Y-%m-%dT%H:%M:%S}.{moment.microsecond:06d}0Z {line}")
    return "\n".join(out) + "\n"
