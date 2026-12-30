"""The data passed between the fetch, diagnose, verify and comment steps, as JSON files."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .edits import Edit


@dataclass
class Context:
    """Facts about the failed run, from the GitHub API rather than from the log."""

    repo: str = "local/local"
    run_id: int = 0
    run_attempt: int = 1
    run_url: str = ""
    workflow: str = ""
    head_sha: str = ""
    failed_jobs: list[str] = field(default_factory=list)
    pr_number: int | None = None
    base_ref: str = ""


@dataclass
class Evidence:
    source: str  # "log" or "file"
    path: str | None
    line: int
    quote: str


@dataclass
class Diagnosis:
    summary: str
    root_cause: str
    category: str
    confidence: str
    file: str | None
    line: int | None
    symbol: str | None
    evidence: list[Evidence]
    fix_explanation: str
    edits: list[Edit]
    # Worked out by this program, never by the model:
    diff: str = ""
    dropped_evidence: int = 0
    notes: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Diagnosis:
        data = dict(data)
        data["evidence"] = [Evidence(**e) for e in data["evidence"]]
        data["edits"] = [Edit(**e) for e in data["edits"]]
        return cls(**data)


@dataclass
class RunStats:
    model: str
    mode: str
    outcome: str  # "diagnosed", or why there is no diagnosis
    turns: int = 0
    seconds: float = 0.0
    cost_usd: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    tool_calls: list[str] = field(default_factory=list)


@dataclass
class Result:
    diagnosis: Diagnosis | None
    stats: RunStats

    def save(self, path: Path) -> None:
        save_json(path, asdict(self))

    @classmethod
    def load(cls, path: Path) -> Result:
        data = load_json(path)
        found = data["diagnosis"]
        return cls(Diagnosis.from_dict(found) if found else None, RunStats(**data["stats"]))


@dataclass
class Verification:
    """status: passed, failed, not_reproduced, no_fix, or error."""

    status: str
    detail: str = ""
    output_tail: str = ""


def save_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def load_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path} does not hold a JSON object")
    return data
