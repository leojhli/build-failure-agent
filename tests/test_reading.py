"""Logs, redaction and read-only repository access."""

import os
import sys

import pytest
from conftest import git

from bfa.logs import Log
from bfa.redact import redact
from bfa.tools import CODE_TOOLS, Toolbox
from bfa.workspace import ToolError, Workspace

STAMP = "2026-01-05T10:00:00.1234567Z "


def test_log_is_cleaned():
    raw = f"\ufeff{STAMP}\x1b[31mred\x1b[0m\r\n{STAMP}10%\r50%\r100%\n{STAMP}  kept indent\n\n"
    assert Log.parse(raw).lines == ("red", "100%", "  kept indent")


def test_empty_log():
    assert Log.parse("").excerpt() == ""


def test_long_log_keeps_the_error_and_fits():
    lines = [f"line {n} " + "x" * 80 for n in range(20_000)]
    lines[12_000] = "E   AssertionError: the real problem"
    lines[12_010] = "##[error]Process completed with exit code 1."
    excerpt = Log.parse("\n".join(lines)).excerpt(20_000)
    assert "12001: E   AssertionError: the real problem" in excerpt
    assert "omitted" in excerpt
    assert len(excerpt) < 22_000


def test_runaway_pattern_is_stopped():
    log = Log(("a" * 60 + "!",))
    with pytest.raises(ValueError, match="too long"):
        log.search(r"^(a|a|b?a)+$")


@pytest.mark.parametrize(
    "secret",
    [
        "ghp_" + "a1" * 18,
        "github_pat_" + "a1" * 20,
        "sk-ant-api03-" + "x9" * 20,
        "AKIA" + "A1B2" * 4,
        "eyJhbGciOiJI.eyJzdWIiOiIx.SflKxwRJSMeKKF2QT4",
        "-----BEGIN RSA PRIVATE KEY-----\nabc\ndef\n-----END RSA PRIVATE KEY-----",
    ],
)
def test_secrets_are_removed(secret):
    text = redact(f"before {secret} after")
    assert "[REDACTED]" in text
    assert secret not in text
    assert text.count("\n") == secret.count("\n")


def test_secret_values_are_removed_but_code_is_not():
    assert "hunter2hunter2" not in redact('DB_PASSWORD="hunter2hunter2"')
    assert "s3cretpw" not in redact("postgres://user:s3cretpw@host/db")
    assert redact("api_key = load_api_key(settings)") == "api_key = load_api_key(settings)"


@pytest.mark.parametrize(
    "path",
    ["../outside.txt", "/etc/passwd", "C:/Windows/win.ini", "app/../../x", "..\\x", "a\0b",
     ".git/config", ".GIT/config", "app/../.git/HEAD"],
)  # fmt: skip
def test_paths_outside_the_repository_are_refused(workspace, path):
    with pytest.raises(ToolError):
        workspace.read_file(path)


@pytest.mark.skipif(sys.platform == "win32", reason="creating links needs extra rights on Windows")
def test_links_out_of_the_repository_are_refused(repo, tmp_path):
    (tmp_path / "secret").write_text("top secret")
    os.symlink(tmp_path / "secret", repo / "link")
    os.symlink(repo / ".git", repo / "hidden")
    workspace = Workspace(repo)
    for path in ("link", "hidden/config"):
        with pytest.raises(ToolError):
            workspace.read_file(path)
    assert "top secret" not in workspace.search_code("secret")


def test_reading_and_searching(workspace):
    assert "2:     return a - b" in workspace.read_file("app/calc.py")
    assert workspace.search_code(r"def \w+", glob="*.py").splitlines() == [
        "app/calc.py:1: def add(a, b):",
        "tests/test_calc.py:4: def test_add():",
    ]
    assert workspace.list_files(glob="*.py") == "app/calc.py\ntests/test_calc.py"
    with pytest.raises(ToolError, match="invalid regular expression"):
        workspace.search_code("(")


def test_history(repo, workspace):
    (repo / "app" / "calc.py").write_text("def add(a, b):\n    return a * b\n", newline="\n")
    git(repo, "commit", "--quiet", "-am", "Change calc")
    log = workspace.recent_commits(path="app/calc.py")
    assert "Change calc" in log and "Add calc" in log
    sha = log.split()[1]
    assert "+    return a * b" in workspace.show_commit(sha)
    for bad in ("--output=x", "HEAD", "; rm"):
        with pytest.raises(ToolError):
            workspace.show_commit(bad)


def test_git_does_not_see_credentials(workspace, monkeypatch):
    seen = {}
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("GITHUB_TOKEN", "x")

    def fake_run(command, env, **_):
        seen.update(env)
        raise FileNotFoundError

    monkeypatch.setattr("bfa.workspace.subprocess.run", fake_run)
    with pytest.raises(ToolError):
        workspace.recent_commits()
    assert not {"ANTHROPIC_API_KEY", "GITHUB_TOKEN"} & set(seen)


def test_every_tool_runs_and_changes_nothing(repo, workspace):
    change = "diff --git a/app/calc.py b/app/calc.py\n+x\ndiff --git a/b.py b/b.py\n+y"
    toolbox = Toolbox(Log(("one", "two")), workspace, change)
    sha = git(repo, "rev-parse", "HEAD").strip()
    calls = {
        "search_log": {"pattern": "TWO"},
        "read_log": {"start_line": 1, "end_line": 9},
        "view_change": {"path": "app/calc.py"},
        "list_files": {},
        "read_file": {"path": "app/calc.py"},
        "search_code": {"pattern": "add"},
        "recent_commits": {"limit": 1},
        "show_commit": {"sha": sha},
    }
    assert set(calls) == {t["name"] for t in toolbox.definitions} - {"submit_diagnosis"}
    output = {name: toolbox.run(name, args) for name, args in calls.items()}
    assert output["search_log"] == "2: two"
    assert "+x" in output["view_change"] and "+y" not in output["view_change"]
    assert git(repo, "status", "--porcelain") == ""


def test_bad_tool_input_is_refused(workspace):
    toolbox = Toolbox(Log(("x",)), workspace, None)
    for name, args in [
        ("read_file", {}),
        ("read_file", {"path": 5}),
        ("read_file", {"path": "a", "mode": "w"}),
        ("read_log", {"start_line": True, "end_line": 2}),
        ("_git", {"args": ["push"]}),
        ("read_text", {"path": "app/calc.py"}),
    ]:
        with pytest.raises(ToolError):
            toolbox.run(name, args)
    assert all("write" not in t["name"] for t in CODE_TOOLS)
