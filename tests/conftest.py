from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from bfa.workspace import Workspace


def git(root: Path, *args: str) -> str:
    config = ["-c", "user.name=Dev", "-c", "user.email=dev@example.com"]
    config += ["-c", "commit.gpgsign=false", "-c", "core.autocrlf=false"]
    done = subprocess.run(["git", *config, *args], cwd=root, capture_output=True, check=True)
    return done.stdout.decode()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "app").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "app" / "calc.py").write_text("def add(a, b):\n    return a - b\n", newline="\n")
    (root / "tests" / "test_calc.py").write_text(
        "from app.calc import add\n\n\ndef test_add():\n    assert add(2, 2) == 4\n", newline="\n"
    )
    git(root, "init", "--quiet")
    git(root, "add", "--all")
    git(root, "commit", "--quiet", "-m", "Add calc")
    return root


@pytest.fixture
def workspace(repo: Path) -> Workspace:
    return Workspace(repo)


def usage(**kw: int) -> SimpleNamespace:
    base = {"input_tokens": 100, "output_tokens": 50}
    base |= {"cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
    return SimpleNamespace(**(base | kw), iterations=None)


def call(name: str, args: dict, id: str = "t1") -> SimpleNamespace:
    return SimpleNamespace(type="tool_use", name=name, input=args, id=id)


def turn(*blocks: SimpleNamespace, stop: str = "tool_use", **kw: int) -> SimpleNamespace:
    return SimpleNamespace(
        content=list(blocks), stop_reason=stop, usage=usage(**kw), model="claude-opus-5-6"
    )


class FakeClient:
    """Plays back prepared responses and records each request."""

    def __init__(self, *responses: SimpleNamespace) -> None:
        self.responses = list(responses)
        self.requests: list[dict] = []
        self.beta = SimpleNamespace(messages=self)

    def stream(self, **request):
        self.requests.append(request | {"messages": list(request["messages"])})
        response = self.responses.pop(0)

        class Stream:
            def __enter__(self):
                return SimpleNamespace(get_final_message=lambda: response)

            def __exit__(self, *_):
                return False

        return Stream()


def answer(**changes) -> dict:
    base = {
        "summary": "add() subtracts.",
        "root_cause": "add() returns a - b.",
        "category": "code_bug",
        "confidence": "high",
        "file": "app/calc.py",
        "line": 2,
        "symbol": "add",
        "evidence": [{"source": "file", "path": "app/calc.py", "line": 9, "quote": "return a - b"}],
        "fix_explanation": "Add instead of subtracting.",
        "edits": [{"path": "app/calc.py", "old_text": "a - b", "new_text": "a + b"}],
    }
    return base | changes
