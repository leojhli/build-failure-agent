"""What each diagnosis cost and how long it took."""

from __future__ import annotations

import json
import statistics
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Price:
    """US dollars per million tokens. Cache writes are for the 5-minute lifetime."""

    input: float
    output: float
    cache_read: float

    @property
    def cache_write(self) -> float:
        return self.input * 1.25


# First-party list prices, checked December 2026.
# https://platform.claude.com/docs/en/about-claude/pricing
PRICES = {
    "claude-opus-5-6": Price(4.0, 20.0, 0.20),
    "claude-opus-5-5": Price(4.0, 20.0, 0.20),
    "claude-opus-5": Price(5.0, 25.0, 0.50),
    "claude-opus-4-8": Price(5.0, 25.0, 0.50),
    "claude-sonnet-5-6": Price(2.0, 10.0, 0.10),
    "claude-sonnet-5-5": Price(2.0, 10.0, 0.10),
}


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float = 0.0

    def add(self, model: str, usage: Any) -> None:
        """Add one response. A refused request can be billed in parts, on two models."""
        parts = [
            (getattr(part, "model", None) or model, part)
            for part in (getattr(usage, "iterations", None) or [])
            if getattr(part, "type", "") in {"message", "fallback_message"}
        ]
        for name, part in parts or [(model, usage)]:
            fresh, out = part.input_tokens or 0, part.output_tokens or 0
            read = part.cache_read_input_tokens or 0
            write = part.cache_creation_input_tokens or 0
            self.input_tokens += fresh
            self.output_tokens += out
            self.cache_read_tokens += read
            self.cache_write_tokens += write
            # An unlisted fallback model is priced at the highest known rate, not at zero.
            price = PRICES.get(name) or max(PRICES.values(), key=lambda p: p.output)
            self.cost_usd += (
                fresh * price.input
                + out * price.output
                + read * price.cache_read
                + write * price.cache_write
            ) / 1_000_000


def append_record(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(record, sort_keys=True) + "\n")


def summarize(records: list[dict[str, Any]]) -> str:
    if not records:
        return "No diagnoses recorded."
    costs = [float(r["cost_usd"]) for r in records]
    times = [float(r["seconds"]) for r in records]
    rows = [
        ("Diagnoses", str(len(records))),
        ("Total cost", f"${sum(costs):.2f}"),
        ("Cost per failure, median", f"${statistics.median(costs):.3f}"),
        ("Cost per failure, highest", f"${max(costs):.3f}"),
        ("Time per failure, median", f"{statistics.median(times):.0f} s"),
        ("Time per failure, longest", f"{max(times):.0f} s"),
    ]
    return "\n".join(f"{name:<28}{value}" for name, value in rows)
