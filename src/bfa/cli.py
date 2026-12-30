"""Command line. Each step reads and writes files, so each can run with different permissions."""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path

from . import __version__
from .agent import DEFAULT_MODEL, Limits, diagnose
from .comment import render
from .costs import append_record, summarize
from .github import GitHub, GitHubError
from .logs import Log
from .redact import redact
from .report import Context, Result, Verification, load_json, save_json
from .sandbox import DockerSandbox, LocalSandbox, Sandbox, verify
from .workspace import Workspace


def _token() -> str:
    token = os.environ.get("GITHUB_TOKEN", "")
    if not token:
        raise SystemExit("Set GITHUB_TOKEN.")
    return token


def cmd_fetch(args: argparse.Namespace) -> int:
    github = GitHub(_token(), args.repo)
    context, log = github.failure(args.run_id)
    save_json(args.out / "context.json", asdict(context))
    (args.out / "build.log").write_text(log, encoding="utf-8")
    if context.pr_number is not None:
        diff = github.pull_diff(context.pr_number)
        if diff is not None:
            (args.out / "change.diff").write_text(diff, encoding="utf-8")
    print(f"{len(context.failed_jobs)} failed job(s), pull request: {context.pr_number}")
    return 0


def cmd_diagnose(args: argparse.Namespace) -> int:
    folder: Path | None = args.context
    log_path = args.log or (folder / "build.log" if folder else None)
    if log_path is None:
        raise SystemExit("Give --log or --context.")
    context = Context(**load_json(folder / "context.json")) if folder else Context()
    diff_path = folder / "change.diff" if folder else None
    change = None
    if diff_path and diff_path.exists():
        change = redact(diff_path.read_text(encoding="utf-8", errors="replace"))

    import anthropic  # here, so that the other commands work without it

    try:
        result = diagnose(
            anthropic.Anthropic(),
            context,
            Log.parse(log_path.read_text(encoding="utf-8", errors="replace")),
            None if args.log_only else Workspace(args.workspace),
            change,
            model=args.model,
            effort=args.effort,
            limits=Limits(args.max_turns, args.max_cost, args.max_seconds),
        )
    except anthropic.AuthenticationError:
        raise SystemExit("The Claude API rejected the credentials.") from None
    except anthropic.APIStatusError as error:
        raise SystemExit(f"The Claude API returned {error.status_code}: {error.message}") from None
    except anthropic.APIConnectionError:
        raise SystemExit("Could not reach the Claude API.") from None
    except (anthropic.AnthropicError, TypeError) as error:
        # Raised when no credentials are configured at all.
        raise SystemExit(f"Could not call the Claude API: {error}") from None
    if args.out:
        result.save(args.out)
    if args.ledger:
        append_record(args.ledger, _record(context, result))
    if not args.out or args.print:
        print(render(context, result, None))
    print(f"{result.stats.outcome}: ${result.stats.cost_usd:.3f}", file=sys.stderr)
    return 0


def _record(context: Context, result: Result) -> dict[str, object]:
    stats = asdict(result.stats)
    stats["tool_calls"] = len(result.stats.tool_calls)
    return {"repo": context.repo, "run_id": context.run_id, **stats}


def cmd_verify(args: argparse.Namespace) -> int:
    result = Result.load(args.diagnosis)
    sandbox: Sandbox
    if args.unsafe_local:
        sandbox = LocalSandbox(args.test, args.setup, args.timeout)
    else:
        sandbox = DockerSandbox(args.image, args.test, args.setup, args.timeout)
    outcome = verify(result.diagnosis, Workspace(args.workspace), sandbox)
    save_json(args.out, asdict(outcome))
    print(f"{outcome.status}: {outcome.detail}")
    return 0


def cmd_comment(args: argparse.Namespace) -> int:
    context = Context(**load_json(args.context / "context.json"))
    result = Result.load(args.diagnosis)
    verification = None
    if args.verification and args.verification.exists():
        verification = Verification(**load_json(args.verification))
    body = render(context, result, verification)
    if args.summary:
        with args.summary.open("a", encoding="utf-8") as file:
            file.write(body)
    if args.dry_run:
        print(body)
    else:
        print(GitHub(_token(), context.repo).upsert_comment(context, body))
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    records = []
    for path in args.files:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                records.append(json.loads(line))
    print(summarize(records))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="bfa", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(required=True, metavar="command")

    p = commands.add_parser("fetch", help="download a failed run's logs and facts")
    p.add_argument("--repo", required=True, help="owner/name")
    p.add_argument("--run-id", required=True, type=int)
    p.add_argument("--out", required=True, type=Path, help="folder to write to")
    p.set_defaults(run=cmd_fetch)

    p = commands.add_parser("diagnose", help="find the cause (calls the Claude API)")
    p.add_argument("--context", type=Path, help="folder written by fetch")
    p.add_argument("--log", type=Path, help="a log file, instead of --context")
    p.add_argument("--workspace", type=Path, default=Path("."), help="checkout of the failed code")
    p.add_argument("--out", type=Path, help="write the diagnosis here as JSON")
    p.add_argument("--print", action="store_true", help="print it even with --out")
    p.add_argument("--ledger", type=Path, help="append cost and time to this JSONL file")
    p.add_argument("--log-only", action="store_true", help="give the model no code tools")
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--effort", default="medium", choices=["low", "medium", "high", "xhigh", "max"])
    p.add_argument("--max-turns", type=int, default=Limits.max_turns)
    p.add_argument("--max-cost", type=float, default=Limits.max_cost_usd, help="US dollars")
    p.add_argument("--max-seconds", type=float, default=Limits.max_seconds)
    p.set_defaults(run=cmd_diagnose)

    p = commands.add_parser("verify", help="test the suggested fix in a sandbox")
    p.add_argument("--diagnosis", required=True, type=Path)
    p.add_argument("--workspace", type=Path, default=Path("."))
    p.add_argument("--test", required=True, help="command that must pass, run without network")
    p.add_argument("--setup", default="", help="install command, run with network access")
    p.add_argument("--image", default="python:3.12-slim")
    p.add_argument("--timeout", type=int, default=600, help="seconds per command")
    p.add_argument("--out", required=True, type=Path)
    p.add_argument(
        "--unsafe-local", action="store_true", help="run on this machine with no isolation"
    )
    p.set_defaults(run=cmd_verify)

    p = commands.add_parser("comment", help="post or update the pull request comment")
    p.add_argument("--context", required=True, type=Path)
    p.add_argument("--diagnosis", required=True, type=Path)
    p.add_argument("--verification", type=Path)
    p.add_argument("--summary", type=Path, help="also append the comment to this file")
    p.add_argument("--dry-run", action="store_true", help="print it instead of posting")
    p.set_defaults(run=cmd_comment)

    p = commands.add_parser("stats", help="summarize cost and time from ledger files")
    p.add_argument("files", nargs="+", type=Path)
    p.set_defaults(run=cmd_stats)
    return parser


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")  # Windows consoles default to a legacy encoding
    args = build_parser().parse_args()
    try:
        return int(args.run(args))
    except (GitHubError, OSError, ValueError) as error:
        print(f"bfa: {error}", file=sys.stderr)
        return 1
