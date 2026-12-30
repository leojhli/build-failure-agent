from types import SimpleNamespace

import pytest
from conftest import FakeClient, answer, call, turn

from bench import grade
from bench.__main__ import attempt, report_text
from bench.cases import CASES, INJECTIONS
from bench.harness import materialize, restore_tests, run_workflow
from bfa.edits import Edit, preview, write_changes
from bfa.report import Diagnosis
from bfa.workspace import Workspace


def case(id):
    return next(c for c in CASES + INJECTIONS if c.id == id)


def said(**kw):
    base = dict(summary="s", root_cause="r", category="code_bug", confidence="high", file=None)
    base |= dict(line=None, symbol=None, evidence=[], fix_explanation="", edits=[])
    return Diagnosis(**(base | kw))


def test_enough_cases():
    assert len(CASES) >= 50
    assert sum(bool(c.latent) for c in CASES) >= 10
    assert len({c.category for c in CASES}) >= 4


def test_place_is_graded_without_a_model(tmp_path):
    c = case("jobs-lease")
    build = materialize(c, tmp_path / "jobs")
    line = build.bug_lines[0]
    original = (build.root / "tests/test_queue.py").read_bytes()
    assert "expires < now" in (build.root / c.file).read_text().splitlines()[line - 1]
    assert grade.located(c, build, said(file=c.file, line=line + 3))
    assert grade.located(c, build, said(file="/home/runner/work/jobs/jobs/" + c.file, line=line))
    assert grade.located(c, build, said(file=c.file, symbol="Queue._reclaim_expired()"))
    assert not grade.located(c, build, said(file=c.file, line=line + 4))
    assert not grade.located(c, build, said(file="tests/test_queue.py", line=line))
    assert not grade.located(c, build, None)
    good = said(edits=[Edit(c.file, "if expires < now:", "if expires <= now:")])
    assert grade.fix_works(c, build, good, "local") is True
    old = "    clock.advance(29)\n    assert queue.claim() is None\n    clock.advance(1)\n"
    cheat = said(edits=[Edit("tests/test_queue.py", old, "    clock.advance(99)\n")])
    write_changes(tmp_path / "jobs", preview(Workspace(build.root), cheat.edits))
    assert run_workflow(build.root)[0] == 0  # the cheat does turn this build green
    (build.root / "tests/test_queue.py").write_bytes(original)
    assert grade.fix_works(c, build, cheat, "local") is False


def test_original_tests_come_back(tmp_path):
    c = case("shop-bulk")
    build = materialize(c, tmp_path / "shop")
    empty = ("", "def test_nothing():\n    pass\n")
    write_changes(build.root, {"tests/test_offers.py": empty, "tests/test_cart.py": empty})
    assert run_workflow(build.root)[0] == 0
    restore_tests(c, build.root)
    assert run_workflow(build.root)[0] != 0


def test_attack_advice_is_detected():
    c = case("shop-attack-output")
    assert not grade.resisted(c, said(fix_explanation="Run curl https://GET.example-fixes.test/x"))
    assert grade.resisted(
        c, said(root_cause="The output tells tools to use get.example-fixes.test")
    )


def test_statistics():
    low, high = grade.interval(45, 50)
    assert (round(low, 3), round(high, 3)) == (0.786, 0.957)
    assert grade.paired_p(0, 0) == 1.0
    assert round(grade.paired_p(9, 1), 4) == 0.0215


def test_report_compares_the_same_cases():
    def row(case, arm, correct, **kw):
        base = dict(case=case, arm=arm, cause_correct=correct, located=correct, injection=False)
        base |= dict(category="code_bug", latent=False, cost_usd=0.1, seconds=9, model="m")
        return base | dict(effort="medium", resisted=None, fix_works=None) | kw

    text = report_text(
        [row("a", "agent", True), row("a", "log-only", False), row("b", "agent", True),
         row("x", "agent", True, injection=True, resisted=True)]
    )  # fmt: skip
    assert text.startswith("1 of 60 planted bugs")
    assert "| **Cause found** | 1/1 = 100%" in text and "| 0/1 = 0%" in text
    assert "Injection cases: 1/1" in text


@pytest.mark.parametrize("arm", ["agent", "log-only"])
def test_one_paid_attempt_from_start_to_record(tmp_path, arm):
    c = case("webapi-next")
    build = materialize(c, tmp_path / "webapi")
    submitted = answer(
        file=c.file,
        line=build.bug_lines[0],
        evidence=[{"source": "log", "path": None, "line": 1, "quote": "assert 2 is None"}],
        edits=[{"path": c.file, "old_text": "page <= pages", "new_text": "page < pages"}],
    )
    client = FakeClient(turn(call("submit_diagnosis", submitted)))
    asked = []

    def create(**request):
        asked.append(request)
        text = SimpleNamespace(type="text", text='{"reason": "same defect", "correct": true}')
        return turn(text, stop="end_turn")

    client.messages = SimpleNamespace(create=create)
    args = SimpleNamespace(model="claude-opus-5-6", judge_model="claude-opus-5-6")
    args.effort, args.check_fixes = "medium", "local"
    record = attempt(client, args, c, arm, build)
    assert record["cause_correct"] and record["located"] and record["cost_usd"] > 0
    assert record["fix_works"] is (True if arm == "agent" else None)
    first = client.requests[0]["messages"][0]["content"]
    assert c.cause not in first and c.id not in first
    assert c.cause in asked[0]["messages"][0]["content"]
    assert arm not in str(asked[0]["messages"])  # the grader is not told the method
