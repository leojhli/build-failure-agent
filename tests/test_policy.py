"""The safety promises in the README, checked against the workflow files themselves."""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).parent.parent
TEXT = (ROOT / ".github/workflows/diagnose.yml").read_text(encoding="utf-8")
JOBS = yaml.safe_load(TEXT)["jobs"]


def runs(job):
    return " ".join(step.get("run", "") for step in JOBS[job]["steps"])


def test_nothing_can_push_or_merge():
    assert yaml.safe_load(TEXT)["permissions"] == {}
    for job in JOBS.values():
        writes = {k for k, v in job["permissions"].items() if v == "write"}
        assert writes <= {"pull-requests"}
    assert not re.search(r"pulls/[^\"']*/merge|gh pr|git push", TEXT)


def test_key_code_and_comment_token_never_share_a_job():
    has_key = {n for n in JOBS if "ANTHROPIC_API_KEY" in str(JOBS[n])}
    can_write = {n for n, j in JOBS.items() if "write" in j["permissions"].values()}
    runs_code = {n for n in JOBS if "bfa verify" in runs(n)}
    sees_code = {n for n in JOBS if "head_sha" in str(JOBS[n]["steps"])}
    assert (has_key, can_write, runs_code) == ({"diagnose"}, {"comment"}, {"verify"})
    assert "comment" not in sees_code


def test_actions_are_pinned_and_checkouts_keep_no_token():
    for path in (ROOT / ".github/workflows").glob("*.yml"):
        for job in yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"].values():
            for step in job["steps"]:
                if "uses" in step:
                    assert re.search(r"@[0-9a-f]{40}$", step["uses"])
                if "checkout" in step.get("uses", ""):
                    assert step["with"]["persist-credentials"] is False


def test_event_text_is_never_put_in_a_script():
    for job in JOBS:
        assert "${{" not in runs(job)


def test_github_client_can_write_only_comments():
    source = (ROOT / "src/bfa/github.py").read_text(encoding="utf-8")
    assert re.findall(r'"(?:POST|PATCH|PUT|DELETE)", (?:f"([^"]+)"|(\w+))', source) == [
        ("/issues/comments/{comment['id']}", ""),
        ("", "path"),
    ]
    assert "/merge" not in source
