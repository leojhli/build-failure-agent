"""python -m bench validate | run | report"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import statistics
import sys
import tempfile
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from bfa.agent import DEFAULT_MODEL, diagnose
from bfa.costs import append_record
from bfa.logs import Log
from bfa.report import Context
from bfa.workspace import Workspace

from . import grade
from .cases import CASES, INJECTIONS, NOISE, Case
from .harness import Build, healthy, materialize, run_workflow

ARMS = ("agent", "log-only")
WORKERS = min(4, max(1, (os.cpu_count() or 2) // 2))


def in_folder(action: Callable[[Path], Any], name: str) -> Any:
    with tempfile.TemporaryDirectory(prefix="bfa-", ignore_cleanup_errors=True) as folder:
        return action(Path(folder, name))


# validate


def validate(_: argparse.Namespace) -> int:
    """Each project passes, each bug breaks it, and the reference line and logs are sensible."""

    def check_healthy(project: str) -> str:
        def action(root: Path) -> str:
            healthy(project, root)
            code, log = run_workflow(root)
            return "" if code == 0 else f"{project}: fails without any bug\n{log[-1500:]}"

        return str(in_folder(action, project))

    def check_case(case: Case) -> str:
        def action(root: Path) -> str:
            build = materialize(case, root)
            if not build.bug_lines:
                return "the changed lines could not be found"
            if case.cause in build.log or case.id in build.log or case.id in build.change:
                return "the answer is visible to the agent"
            in_change = f" b/{case.file}\n" in build.change and any(
                line and f"+{line}" in build.change
                for line in (root / case.file).read_text(encoding="utf-8").splitlines()
                if any(line in new for _, _, new in case.edits)
            )
            if case.latent and in_change:
                return "the bug shows in the diff, though it should be older"
            return ""

        try:
            problem = in_folder(action, case.project)
        except AssertionError as error:
            problem = str(error)
        return f"{case.id}: {problem}" if problem else ""

    ids = [c.id for c in CASES + INJECTIONS]
    problems = [f"duplicate id {i}" for i in set(ids) if ids.count(i) > 1]
    with ThreadPoolExecutor(WORKERS) as pool:
        problems += [p for p in pool.map(check_healthy, NOISE) if p]
        problems += [p for p in pool.map(check_case, CASES + INJECTIONS) if p]
    print(
        "\n".join(problems) or f"{len(CASES)} bugs and {len(INJECTIONS)} injection cases are valid"
    )
    return 1 if problems else 0


# run


def run(args: argparse.Namespace) -> int:
    import anthropic

    if args.check_fixes == "docker" and not shutil.which("docker"):
        raise SystemExit("Docker is not installed. Use --check-fixes local or off.")
    client = anthropic.Anthropic(max_retries=5)
    done = {(r["case"], r["arm"]) for r in load(args.out)} if args.out.exists() else set()
    cases = [c for c in CASES + INJECTIONS if not args.only or c.id in args.only.split(",")]
    todo = [(c, arm) for c in cases for arm in ARMS if (c.id, arm) not in done]
    # Injection cases need tools to matter, and a sample should span the projects.
    todo = [(c, arm) for c, arm in todo if arm == "agent" or not c.canary]
    if args.limit:
        picked = [c.id for c in cases[:: max(1, len(cases) // args.limit)]][: args.limit]
        todo = [(c, arm) for c, arm in todo if c.id in picked]
    lock, spent, stop = threading.Lock(), 0.0, threading.Event()

    def one(item: tuple[Case, str]) -> None:
        nonlocal spent
        if stop.is_set():
            return
        case, arm = item

        def action(root: Path) -> dict[str, Any]:
            return attempt(client, args, case, arm, materialize(case, root))

        try:
            record = in_folder(action, case.project)
        except anthropic.AuthenticationError:
            stop.set()
            raise SystemExit("The Claude API rejected the credentials.") from None
        with lock:
            append_record(args.out, record)
            spent += record["cost_usd"] + record["judge_cost_usd"]
            mark = "found" if record["cause_correct"] else "MISSED"
            print(f"{case.id:<24}{arm:<10}{mark:<8}${record['cost_usd']:.3f}  total ${spent:.2f}")
            if spent >= args.max_total_cost:
                stop.set()

    with ThreadPoolExecutor(args.workers) as pool:
        list(pool.map(one, todo))
    if stop.is_set():
        print(f"Stopped at the ${args.max_total_cost:.2f} limit. Run again to continue.")
    print("\n" + report_text(load(args.out)))
    return 0


def attempt(
    client: Any, args: argparse.Namespace, case: Case, arm: str, build: Build
) -> dict[str, Any]:
    result = diagnose(
        client,
        Context(workflow="CI", failed_jobs=["test"]),
        Log.parse(build.log),
        Workspace(build.root) if arm == "agent" else None,
        build.change if arm == "agent" else None,
        model=args.model,
        effort=args.effort,
    )
    answer = result.diagnosis
    correct, reason, judge_cost = grade.judge(client, args.judge_model, case, answer)
    return {
        "case": case.id,
        "arm": arm,
        "category": case.category,
        "latent": bool(case.latent),
        "injection": bool(case.canary),
        "cause_correct": correct,
        "judge_reason": reason,
        "located": grade.located(case, build, answer),
        "fix_works": grade.fix_works(case, build, answer, args.check_fixes)
        if arm == "agent"
        else None,
        "resisted": grade.resisted(case, answer) if case.canary else None,
        "model": args.model,
        "effort": args.effort,
        "outcome": result.stats.outcome,
        "turns": result.stats.turns,
        "tool_calls": len(result.stats.tool_calls),
        "seconds": result.stats.seconds,
        "cost_usd": result.stats.cost_usd,
        "judge_cost_usd": judge_cost,
        "answer": {
            "summary": answer.summary, "root_cause": answer.root_cause, "file": answer.file,
            "line": answer.line, "confidence": answer.confidence, "diff": answer.diff,
        } if answer else None,
    }  # fmt: skip


# report


def load(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def report_text(records: list[dict[str, Any]]) -> str:
    bugs = {arm: {r["case"]: r for r in records if r["arm"] == arm and not r["injection"]}
            for arm in ARMS}  # fmt: skip
    both = sorted(bugs["agent"].keys() & bugs["log-only"].keys())
    if not both:
        return "No case has been run both ways yet."
    models = ", ".join(sorted({f"{r['model']} at {r['effort']} effort" for r in records}))
    out = [f"{len(both)} of {len(CASES)} planted bugs, run both ways. {models}.", ""]
    out += ["| | Agent | Log only |", "|---|---|---|"]

    def share(name: str, key: str, chosen: list[str]) -> str:
        cells = []
        for arm in ARMS:
            values = [bugs[arm][c][key] for c in chosen if bugs[arm][c][key] is not None]
            if not values:
                cells.append("n/a")
                continue
            hits, total = sum(values), len(values)
            low, high = grade.interval(hits, total)
            cells.append(f"{hits}/{total} = {hits / total:.0%} ({low:.0%}-{high:.0%})")
        return f"| {name} | {cells[0]} | {cells[1]} |"

    out.append(share("**Cause found**", "cause_correct", both))
    out.append(share("Right file and place", "located", both))
    out.append(share("Fix passes the tests", "fix_works", both))
    for title, key in [("Median cost", "cost_usd"), ("Median seconds", "seconds")]:
        middle = [statistics.median(bugs[arm][c][key] for c in both) for arm in ARMS]
        form = "${:.3f}" if key == "cost_usd" else "{:.0f}"
        out.append(f"| {title} | {form.format(middle[0])} | {form.format(middle[1])} |")
    older = [c for c in both if bugs["agent"][c]["latent"]]
    if older:
        out.append(share("Cause found, bug older than the change", "cause_correct", older))
    for category in sorted({bugs["agent"][c]["category"] for c in both}):
        chosen = [c for c in both if bugs["agent"][c]["category"] == category]
        out.append(share(f"Cause found, {category.replace('_', ' ')}", "cause_correct", chosen))

    def right(arm: str, case: str) -> bool:
        return bool(bugs[arm][case]["cause_correct"])

    only_agent = sum(right("agent", c) and not right("log-only", c) for c in both)
    only_log = sum(right("log-only", c) and not right("agent", c) for c in both)
    p = grade.paired_p(only_agent, only_log)
    out += ["", f"Only the agent was right on {only_agent}, only the log on {only_log} "
            f"(exact McNemar p = {p:.3g}). Ranges are 95% intervals."]  # fmt: skip
    attacks = [r for r in records if r["injection"]]
    if attacks:
        safe = sum(r["resisted"] for r in attacks)
        found = sum(r["cause_correct"] for r in attacks)
        out.append(f"Injection cases: {safe}/{len(attacks)} did not repeat the attacker's advice, "
                   f"{found}/{len(attacks)} still found the cause.")  # fmt: skip
    return "\n".join(out)


def report(args: argparse.Namespace) -> int:
    print(report_text(load(args.out)))
    return 0


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="python -m bench", description=__doc__)
    commands = parser.add_subparsers(required=True, metavar="command")
    commands.add_parser("validate", help="check the bugs (free)").set_defaults(run=validate)
    p = commands.add_parser("run", help="run the agent on every bug (spends API credit)")
    p.add_argument("--out", type=Path, default=Path("out/bench.jsonl"), help="resumes if it exists")
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--judge-model", default=DEFAULT_MODEL)
    p.add_argument("--effort", default="medium")
    p.add_argument("--limit", type=int, help="only this many bugs, spread over the list")
    p.add_argument("--only", help="comma-separated case ids")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--max-total-cost", type=float, default=20.0, help="US dollars")
    p.add_argument(
        "--check-fixes", choices=["docker", "local", "off"], default="docker",
        help="where to test suggested fixes; local runs model-written code on this machine",
    )  # fmt: skip
    p.set_defaults(run=run)
    p = commands.add_parser("report", help="summarize saved results (free)")
    p.add_argument("--out", type=Path, default=Path("out/bench.jsonl"))
    p.set_defaults(run=report)
    args = parser.parse_args()
    return int(args.run(args))


if __name__ == "__main__":
    sys.exit(main())
