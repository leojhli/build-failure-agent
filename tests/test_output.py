"""The sandbox, the comment and the GitHub calls."""

import json
import shutil
import sys
import threading
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from bfa.comment import render
from bfa.edits import Edit
from bfa.github import MARKER, GitHub, GitHubError
from bfa.report import Context, Diagnosis, Evidence, Result, RunStats, Verification
from bfa.sandbox import DockerSandbox, LocalSandbox, SandboxError, verify

STATS = RunStats("claude-opus-5-6", "agent", "diagnosed", turns=3, seconds=12, cost_usd=0.05)
FIX = Diagnosis(
    summary="add() subtracts.", root_cause="It returns a - b.", category="code_bug",
    confidence="high", file="app/calc.py", line=2, symbol="add",
    evidence=[Evidence("file", "app/calc.py", 2, "return a - b")],
    fix_explanation="Add instead.", edits=[Edit("app/calc.py", "a - b", "a + b")],
    diff="--- a/app/calc.py\n+++ b/app/calc.py\n-    return a - b\n+    return a + b\n",
)  # fmt: skip
CONTEXT = Context("o/r", 7, 1, "https://github.com/o/r/actions/runs/7", "CI", "a" * 40, ["test"], 5)
TEST = f'"{sys.executable}" -m pytest -q -p no:cacheprovider'


def show(diagnosis=FIX, verification=None):
    return render(CONTEXT, Result(diagnosis, STATS), verification)


# Sandbox


def test_working_fix_passes_and_the_checkout_is_untouched(repo, workspace):
    result = verify(FIX, workspace, LocalSandbox(TEST))
    assert result.status == "passed"
    assert "a - b" in (repo / "app" / "calc.py").read_text()


def test_wrong_fix_fails(workspace):
    wrong = replace(FIX, edits=[Edit("app/calc.py", "a - b", "a * a * b")])
    result = verify(wrong, workspace, LocalSandbox(TEST))
    assert result.status == "failed" and "assert 8 == 4" in result.output_tail


class Scripted:
    def __init__(self, *codes):
        self.codes = list(codes)

    def run(self, files):
        code = self.codes.pop(0)
        if isinstance(code, Exception):
            raise code
        return code, "output"


def test_other_outcomes(workspace):
    assert verify(FIX, workspace, Scripted(0)).status == "not_reproduced"
    assert verify(FIX, workspace, Scripted(1, 124)).detail.endswith("timed out.")
    assert verify(FIX, workspace, Scripted(SandboxError("no docker"))).status == "error"
    assert verify(None, workspace, Scripted()).status == "no_fix"
    escape = replace(FIX, edits=[Edit("../x", "", "y")])
    assert verify(escape, workspace, Scripted()).status == "error"


def test_local_sandbox_hides_credentials(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "topsecret")
    command = f'"{sys.executable}" -c "import os; print(sorted(os.environ))"'
    code, output = LocalSandbox(command).run(tmp_path)
    assert code == 0 and "ANTHROPIC_API_KEY" not in output


def test_docker_tests_run_without_network_or_host_access():
    args = DockerSandbox("img", "pytest").create_args("n", "img", "pytest", "none")
    joined = " ".join(args)
    for wanted in ("--network none", "--cap-drop ALL", "--memory 2g", "--pids-limit 512"):
        assert wanted in joined
    for unwanted in ("--volume", "-v ", "--mount", "--env", "-e ", "--privileged", "docker.sock"):
        assert unwanted not in joined


def test_missing_docker_is_reported(workspace):
    result = verify(FIX, workspace, DockerSandbox("img", "true", docker="no-such-docker"))
    assert result.status == "error" and "docker" in result.detail


@pytest.mark.skipif(
    sys.platform == "win32" or not shutil.which("docker"), reason="needs Docker with Linux images"
)
def test_real_docker(workspace):
    check = 'python -c "from app.calc import add; assert add(2, 2) == 4"'
    image = "python:3.12-slim"
    assert verify(FIX, workspace, DockerSandbox(image, check)).status == "passed"
    assert verify(FIX, workspace, DockerSandbox(image, check, "touch /ready")).status == "passed"
    online = "python -c \"import socket; socket.create_connection(('1.1.1.1', 53), 3)\""
    assert DockerSandbox(image, online).run(workspace.root)[0] != 0
    slow = DockerSandbox(image, "sleep 60", timeout=3)
    assert slow.run(workspace.root)[0] == 124


# Comment


def test_tested_fix_is_shown():
    body = show(verification=Verification("passed"))
    assert body.startswith(MARKER)
    assert "`app/calc.py:2` (high confidence)" in body
    assert "```diff\n--- a/app/calc.py" in body
    assert "Tested in a sandbox" in body and "$0.050" in body


def test_failed_fix_is_not_shown():
    body = show(verification=Verification("failed", "With this fix, the tests still fail."))
    assert "```diff" not in body and "a + b" not in body
    assert "did not work" in body


def test_untested_fix_says_so():
    assert "**Not tested.**" in show()
    assert "**Not tested.** Docker broke" in show(
        verification=Verification("error", "Docker broke")
    )


def test_no_diagnosis():
    assert "no cause found" in render(
        CONTEXT, Result(None, replace(STATS, outcome="refusal")), None
    )


def test_hostile_text_is_made_harmless():
    hostile = (
        "/merge now ![x](https://evil.test/?q=1) [click](https://evil.test) <img src=x> "
        "<!-- hidden --> @octocat please `ok` \u202egnp.exe www.evil.test ghp_" + "a1" * 18
    )
    evil = replace(
        FIX, summary=hostile, root_cause=hostile, fix_explanation=hostile,
        evidence=[Evidence("log", None, 1, "`` ` @octocat")], diff="+````\n+```\n+@x\n",
        file="a`b](http://evil.test)",
    )  # fmt: skip
    body = show(evil, Verification("passed"))
    text = body.replace("@<!-- -->", "@~").replace(MARKER, "").split("```diff")[0]
    assert "![" not in text and "](https://evil" not in text and "<img" not in text
    assert "<!--" not in text and "@octocat please" not in text and "\u202e" not in text
    assert "ghp_" not in text and "`ok`" in text
    assert "`https://evil.test/?q=1)`" in text and "`www.evil.test`" in text
    assert not any(line.startswith("/") for line in body.splitlines())
    assert "`````diff" in body  # the fence is longer than any inside it


# GitHub


@pytest.fixture
def server():
    """A small stand-in for the GitHub API. `routes` maps 'METHOD path' to a reply."""
    routes, seen = {}, []

    class Handler(BaseHTTPRequestHandler):
        def reply(self):
            size = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(size)) if size else None
            path = self.path.split("?")[0].removeprefix("/repos/o/r")
            accept = self.headers.get("Accept", "")
            seen.append((self.command, path, body, self.headers.get("Authorization")))
            key = f"{self.command} {path}" + (" diff" if accept.endswith("diff") else "")
            status, answer = routes.get(key, (404, {"message": "Not Found"}))
            data = answer if isinstance(answer, bytes) else json.dumps(answer).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = do_PATCH = reply

        def log_message(self, *_):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    api = GitHub("token", "o/r", f"http://127.0.0.1:{httpd.server_port}")
    yield api, routes, seen
    httpd.shutdown()
    httpd.server_close()


def test_fetches_failed_jobs_and_finds_a_fork_pull_request(server):
    api, routes, _ = server
    pull = {"number": 5, "head": {"sha": "abc"}, "base": {"ref": "main"}}
    stale = {"number": 4, "head": {"sha": "old"}, "base": {"ref": "main"}}
    routes["GET /actions/runs/7"] = 200, {
        "run_attempt": 2, "html_url": "https://x", "name": "CI", "head_sha": "abc",
        "head_branch": "fix", "event": "pull_request", "pull_requests": [],
        "head_repository": {"owner": {"login": "someone"}},
    }  # fmt: skip
    routes["GET /actions/runs/7/attempts/2/jobs"] = 200, {
        "jobs": [
            {"id": 1, "name": "lint", "conclusion": "success"},
            {"id": 2, "name": "test", "conclusion": "failure",
             "steps": [{"name": "pytest", "conclusion": "failure"}]},
            {"id": 3, "name": "gone", "conclusion": "failure"},
        ]
    }  # fmt: skip
    routes["GET /actions/jobs/2/logs"] = 200, b"boom"
    routes["GET /pulls"] = 200, [stale, pull]
    context, log = api.failure(7)
    assert context.pr_number == 5 and context.failed_jobs == ["test", "gone"]
    assert "=== Job: test | failed step: pytest ===\nboom" in log
    assert "could not be read: 404" in log
    del routes["GET /actions/jobs/2/logs"]
    with pytest.raises(GitHubError, match="404"):
        api.failure(7)


def test_token_is_not_sent_to_the_log_storage(server, monkeypatch):
    api, _, _ = server
    asked = []

    class Reply:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self, _):
            return b"log"

    def fake_open(url, timeout, context):
        asked.append(url)
        return Reply()

    monkeypatch.setattr("bfa.github.urllib.request.urlopen", fake_open)
    assert api._follow("https://storage.test/signed") == b"log"
    assert asked == ["https://storage.test/signed"]  # a bare address, so no headers
    with pytest.raises(Exception, match="not https"):
        api._follow("http://storage.test/x")


def test_too_large_a_diff_is_skipped(server):
    api, routes, _ = server
    routes["GET /pulls/5 diff"] = 406, {}
    assert api.pull_diff(5) is None


def comment(id, login, body):
    return {"id": id, "user": {"login": login}, "body": body, "html_url": f"https://c/{id}"}


def test_one_comment_is_kept_up_to_date(server):
    api, routes, seen = server
    routes["GET /pulls/5"] = 200, {"head": {"sha": "a" * 40}, "state": "open"}
    routes["GET /issues/5/comments"] = 200, [comment(1, "stranger", MARKER + " fake")]
    routes["POST /issues/5/comments"] = 201, comment(2, "github-actions[bot]", "")
    assert api.upsert_comment(CONTEXT, "body").startswith("created")
    routes["GET /issues/5/comments"][1].append(comment(2, "github-actions[bot]", MARKER + " old"))
    routes["PATCH /issues/comments/2"] = 200, {}
    assert api.upsert_comment(CONTEXT, "new") == "updated https://c/2"
    writes = [(m, p) for m, p, _, _ in seen if m != "GET"]
    assert writes == [("POST", "/issues/5/comments"), ("PATCH", "/issues/comments/2")]


def test_outdated_or_missing_pull_request_is_left_alone(server):
    api, routes, seen = server
    routes["GET /pulls/5"] = 200, {"head": {"sha": "newer"}, "state": "open"}
    assert "newer commits" in api.upsert_comment(CONTEXT, "x")
    assert "does not belong" in api.upsert_comment(replace(CONTEXT, pr_number=None), "x")
    assert all(m == "GET" for m, *_ in seen)


def test_repo_name_is_checked():
    for bad in ("x", "a/b/c", "/b"):
        with pytest.raises(ValueError):
            GitHub("t", bad)
