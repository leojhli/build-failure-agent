"""The few GitHub REST calls this needs. Only `upsert_comment` writes anything."""

from __future__ import annotations

import json
import os
import ssl
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

import certifi

from .report import Context

MARKER = "<!-- build-failure-agent -->"
FAILED = {"failure", "timed_out", "startup_failure"}
MAX_LOG_BYTES = 30_000_000


class GitHubError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(f"GitHub returned {status}: {message}")
        self.status = status


def _tls() -> ssl.SSLContext:
    # Python on Windows can pick up expired certificates from the system store.
    return ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE") or certifi.where())


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


class GitHub:
    def __init__(self, token: str, repo: str, api: str = "https://api.github.com") -> None:
        owner, _, name = repo.partition("/")
        if not owner or not name or "/" in name:
            raise ValueError("repo must look like owner/name")
        self.repo = repo
        self._base = f"{api}/repos/{urllib.parse.quote(owner)}/{urllib.parse.quote(name)}"
        self._token = token
        self._opener = urllib.request.build_opener(
            _NoRedirect, urllib.request.HTTPSHandler(context=_tls())
        )

    def request(
        self, method: str, path: str, body: Any = None, accept: str = "application/vnd.github+json"
    ) -> bytes:
        request = urllib.request.Request(  # noqa: S310  # the base URL is fixed above
            self._base + path,
            method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={
                "Authorization": f"Bearer {self._token}",
                "Accept": accept,
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "build-failure-agent",
            },
        )
        try:
            with self._opener.open(request, timeout=60) as response:
                return bytes(response.read(MAX_LOG_BYTES))
        except urllib.error.HTTPError as error:
            location = error.headers.get("Location", "")
            if error.code in {301, 302, 307, 308} and method == "GET":
                return self._follow(location)
            raise GitHubError(error.code, error.read(500).decode("utf-8", "replace")) from None

    @staticmethod
    def _follow(location: str) -> bytes:
        """Logs are served from storage by a signed link. The token must not be sent there."""
        if not location.startswith("https://"):
            raise GitHubError(302, "redirected to an address that is not https")
        with urllib.request.urlopen(location, timeout=60, context=_tls()) as response:  # noqa: S310
            return bytes(response.read(MAX_LOG_BYTES))

    def get(self, path: str) -> Any:
        return json.loads(self.request("GET", path))

    def pages(self, path: str, key: str | None = None) -> list[Any]:
        items: list[Any] = []
        joiner = "&" if "?" in path else "?"
        for page in range(1, 21):
            data = self.get(f"{path}{joiner}per_page=100&page={page}")
            batch = data[key] if key else data
            items += batch
            if len(batch) < 100:
                break
        return items

    # Reading

    def failure(self, run_id: int, max_jobs: int = 5) -> tuple[Context, str]:
        """The facts about a failed run, and the logs of its failed jobs."""
        run = self.get(f"/actions/runs/{run_id}")
        attempt = int(run.get("run_attempt") or 1)
        jobs = self.pages(f"/actions/runs/{run_id}/attempts/{attempt}/jobs", "jobs")
        failed = [job for job in jobs if job.get("conclusion") in FAILED]
        logs = []
        problems: list[GitHubError] = []
        for job in failed[:max_jobs]:
            try:
                raw = self.request("GET", f"/actions/jobs/{job['id']}/logs")
                text = raw.decode("utf-8", errors="replace")
            except GitHubError as error:
                text = f"[the log of this job could not be read: {error.status}]"
                problems.append(error)
            steps = [s["name"] for s in job.get("steps") or [] if s.get("conclusion") in FAILED]
            logs.append(f"=== Job: {job['name']} | failed step: {', '.join(steps)} ===\n{text}")
        if logs and len(problems) == len(logs):
            raise problems[0]  # guessing without any log would only cost money
        pull = self._find_pull(run)
        context = Context(
            repo=self.repo,
            run_id=run_id,
            run_attempt=attempt,
            run_url=run["html_url"],
            workflow=run.get("name") or "",
            head_sha=run["head_sha"],
            failed_jobs=[job["name"] for job in failed],
            pr_number=pull["number"] if pull else None,
            base_ref=pull["base"]["ref"] if pull else "",
        )
        return context, "\n".join(logs)

    def _find_pull(self, run: dict[str, Any]) -> dict[str, Any] | None:
        """The run lists no pull request when the branch is in a fork, so look it up by branch."""
        if run.get("event") not in {"pull_request", "pull_request_target"}:
            return None
        owner = ((run.get("head_repository") or {}).get("owner") or {}).get("login")
        if not owner or not run.get("head_branch"):
            return None
        head = urllib.parse.quote(f"{owner}:{run['head_branch']}", safe="")
        pulls = self.get(f"/pulls?state=open&head={head}")
        same = [p for p in pulls if p["head"]["sha"] == run["head_sha"]]
        return same[0] if same else None

    def pull_diff(self, number: int) -> str | None:
        try:
            raw = self.request("GET", f"/pulls/{number}", accept="application/vnd.github.diff")
        except GitHubError as error:
            if error.status in {404, 406, 422}:  # 406: too large to show
                return None
            raise
        return raw.decode("utf-8", errors="replace")

    # Writing

    def upsert_comment(self, context: Context, body: str) -> str:
        """Keep one comment per pull request: update the last one, or add the first."""
        if context.pr_number is None:
            return "skipped: this run does not belong to an open pull request"
        pull = self.get(f"/pulls/{context.pr_number}")
        if pull["head"]["sha"] != context.head_sha:
            return "skipped: the pull request has newer commits"
        if pull["state"] != "open":
            return "skipped: the pull request is closed"
        for comment in self.pages(f"/issues/{context.pr_number}/comments"):
            # Anyone can type the marker, so check that a bot wrote the comment.
            by_bot = (comment.get("user") or {}).get("login") == "github-actions[bot]"
            if by_bot and (comment.get("body") or "").startswith(MARKER):
                self.request("PATCH", f"/issues/comments/{comment['id']}", {"body": body})
                return f"updated {comment['html_url']}"
        path = f"/issues/{context.pr_number}/comments"
        created = json.loads(self.request("POST", path, {"body": body}))
        return f"created {created['html_url']}"
