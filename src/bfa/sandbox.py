"""Try a suggested fix in a throwaway environment before anyone sees it.

The code under test comes from a pull request and the fix from a model, so neither is trusted.
In Docker, dependencies are installed with network access. The tests then run with no network,
no capabilities, and limits on memory, CPU, processes and time. Files are copied in rather than
mounted, so nothing can be written back.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from .edits import preview, write_changes
from .redact import redact
from .report import Diagnosis, Verification
from .workspace import ToolError, Workspace

TAIL_CHARS = 4000
TIMED_OUT = 124


class SandboxError(Exception):
    """The sandbox itself broke, so nothing was learned about the fix."""


class Sandbox(Protocol):
    def run(self, files: Path) -> tuple[int, str]:
        """Install and test the code in `files`. Returns the exit code and the output."""


@dataclass
class DockerSandbox:
    image: str
    test_command: str
    setup_command: str = ""
    timeout: int = 600
    memory: str = "2g"
    cpus: str = "2"
    docker: str = "docker"
    _containers: list[str] = field(default_factory=list)
    _images: list[str] = field(default_factory=list)

    def run(self, files: Path) -> tuple[int, str]:
        try:
            image = self.image
            source: Path | None = files
            if self.setup_command:
                name = self._create(image, self.setup_command, network="bridge")
                self._copy_in(files, name)
                code, output = self._start(name)
                if code != 0:
                    return code, output
                image = f"bfa-sandbox:{uuid.uuid4().hex[:12]}"
                self._docker("commit", name, image)
                self._images.append(image)
                source = None  # already inside the committed image
            name = self._create(image, self.test_command, network="none")
            if source is not None:
                self._copy_in(source, name)
            return self._start(name)
        finally:
            self._clean_up()

    def create_args(self, name: str, image: str, command: str, network: str) -> list[str]:
        limits = ["--memory", self.memory, "--memory-swap", self.memory, "--cpus", self.cpus]
        limits += ["--pids-limit", "512", "--security-opt", "no-new-privileges"]
        if network == "none":
            limits += ["--cap-drop", "ALL"]
        # No --env, --volume or Docker socket: the container gets nothing from the host.
        args = ["create", "--name", name, "--network", network, *limits, "--workdir", "/work"]
        return [*args, "--entrypoint", "/bin/sh", image, "-c", command]

    def _create(self, image: str, command: str, network: str) -> str:
        name = f"bfa-{uuid.uuid4().hex[:12]}"
        self._docker(*self.create_args(name, image, command, network), timeout=600)
        self._containers.append(name)
        return name

    def _copy_in(self, files: Path, name: str) -> None:
        self._docker("cp", f"{files}{os.sep}.", f"{name}:/work")

    def _start(self, name: str) -> tuple[int, str]:
        try:
            done = subprocess.run(
                [self.docker, "start", "--attach", name],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=self.timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            self._docker("kill", name, check=False)
            return TIMED_OUT, _text(error.stdout) + f"\nTimed out after {self.timeout} s"
        return done.returncode, _text(done.stdout)

    def _docker(self, *args: str, check: bool = True, timeout: int = 300) -> None:
        try:
            done = subprocess.run(
                [self.docker, *args], capture_output=True, timeout=timeout, check=False
            )
        except (FileNotFoundError, subprocess.TimeoutExpired) as error:
            raise SandboxError(f"docker {args[0]}: {error}") from None
        if check and done.returncode != 0:
            raise SandboxError(f"docker {args[0]} failed: {_text(done.stderr).strip()[:500]}")

    def _clean_up(self) -> None:
        for name in self._containers:
            self._docker("rm", "--force", "--volumes", name, check=False)
        for image in self._images:
            self._docker("rmi", "--force", image, check=False)
        self._containers.clear()
        self._images.clear()


@dataclass
class LocalSandbox:
    """Runs directly on this machine. NOT isolated: only for code you would run yourself."""

    test_command: str
    setup_command: str = ""
    timeout: int = 600

    def run(self, files: Path) -> tuple[int, str]:
        keep = {"PATH", "SYSTEMROOT", "TEMP", "TMP", "HOME", "USERPROFILE", "LANG", "COMSPEC"}
        env = {k: v for k, v in os.environ.items() if k.upper() in keep}
        output = ""
        for command in filter(None, [self.setup_command, self.test_command]):
            try:
                done = subprocess.run(  # noqa: S602  # the command is the user's own setting
                    command,
                    shell=True,
                    cwd=files,
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    timeout=self.timeout,
                    check=False,
                )
            except subprocess.TimeoutExpired as error:
                return TIMED_OUT, output + _text(error.stdout) + "\nTimed out"
            output += _text(done.stdout)
            if done.returncode != 0:
                return done.returncode, output
        return 0, output


def verify(diagnosis: Diagnosis | None, workspace: Workspace, sandbox: Sandbox) -> Verification:
    """Check that the tests fail as they are, and pass once the fix is applied."""
    if diagnosis is None or not diagnosis.edits:
        return Verification("no_fix", "No code change was suggested.")
    try:
        # Worked out again here, because the diagnosis arrived as a file from another job.
        changes = preview(workspace, diagnosis.edits)
    except ToolError as error:
        return Verification("error", f"The fix does not apply: {error}")
    with tempfile.TemporaryDirectory(prefix="bfa-", ignore_cleanup_errors=True) as folder:
        before, after = Path(folder, "before"), Path(folder, "after")
        for copy in (before, after):
            shutil.copytree(
                workspace.root, copy, symlinks=True, ignore=shutil.ignore_patterns(".git")
            )
        try:
            write_changes(after, changes)
            code, output = sandbox.run(before)
            if code == 0:
                return Verification(
                    "not_reproduced",
                    "The tests passed in the sandbox even without the fix, so it proves nothing.",
                )
            code, output = sandbox.run(after)
        except (SandboxError, ToolError, OSError) as error:
            return Verification("error", redact(str(error))[:500])
    if code == 0:
        return Verification("passed", "The tests failed without this fix and pass with it.")
    why = "timed out" if code == TIMED_OUT else f"still fail (exit code {code})"
    return Verification("failed", f"With this fix, the tests {why}.", redact(output)[-TAIL_CHARS:])


def _text(data: bytes | str | None) -> str:
    return data.decode("utf-8", errors="replace") if isinstance(data, bytes) else data or ""
