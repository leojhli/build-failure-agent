"""Turn a raw GitHub Actions log into something short enough to reason about."""

from __future__ import annotations

import re
from dataclasses import dataclass

import regex

from .redact import redact

_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_TIMESTAMP = re.compile(r"^\ufeff?\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d+Z ?")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_SIGNAL = re.compile(
    r"##\[error\]|\berror\b|\bfailed\b|\bfailure\b|\bfatal\b|\bpanic\b|exception|traceback"
    r"|^E  |segmentation fault|not found|cannot find|timed out|exit code [1-9]",
    re.I,
)
SEARCH_TIMEOUT = 2.0


@dataclass(frozen=True)
class Log:
    """A cleaned log. Line numbers are 1-based and stable for the whole diagnosis."""

    lines: tuple[str, ...]

    @classmethod
    def parse(cls, raw: str) -> Log:
        cleaned = []
        for line in raw.replace("\r\n", "\n").split("\n"):
            line = _TIMESTAMP.sub("", line)
            line = _ANSI.sub("", line)
            # A progress bar redraws with bare carriage returns. Only its last state matters.
            line = line.rstrip("\r").rsplit("\r", 1)[-1]
            cleaned.append(_CONTROL.sub("", line))
        while cleaned and not cleaned[-1].strip():
            cleaned.pop()
        return cls(tuple(redact("\n".join(cleaned)).split("\n")) if cleaned else ())

    def numbered(self, start: int, end: int) -> str:
        start, end = max(1, start), min(len(self.lines), end)
        return "\n".join(f"{n}: {self.lines[n - 1][:1000]}" for n in range(start, end + 1))

    def search(self, pattern: str, limit: int = 60) -> list[int]:
        """Line numbers that match. Raises ValueError for a bad or runaway pattern."""
        try:
            compiled = regex.compile(pattern, regex.IGNORECASE)
            hits = []
            for number, line in enumerate(self.lines, 1):
                if compiled.search(line, timeout=SEARCH_TIMEOUT):
                    hits.append(number)
                    if len(hits) >= limit:
                        break
            return hits
        except regex.error as error:
            raise ValueError(f"invalid regular expression: {error}") from None
        except TimeoutError:
            raise ValueError("the regular expression took too long; use a simpler one") from None

    def excerpt(self, max_chars: int = 40_000) -> str:
        """The whole log if it fits, else the parts most likely to explain the failure."""
        total = len(self.lines)
        whole = self.numbered(1, total)
        if len(whole) <= max_chars:
            return whole

        # In priority order: the end of each failing step, then the first signals, then the tail.
        wanted: list[tuple[int, int]] = []
        errors = [n for n, line in enumerate(self.lines, 1) if line.startswith("##[error]")]
        wanted += [(n - 80, n + 2) for n in errors[:5]]
        signals = [n for n, line in enumerate(self.lines, 1) if _SIGNAL.search(line)]
        wanted += [(n - 4, n + 12) for n in signals[:40]]
        wanted.append((total - 60, total))

        chosen: set[int] = set()
        used = 0
        for start, end in wanted:
            # Walk backwards: the lines nearest the error matter most if space runs out.
            for n in range(min(total, end), max(1, start) - 1, -1):
                if n in chosen:
                    continue
                cost = len(str(n)) + 3 + min(1000, len(self.lines[n - 1]))
                if used + cost > max_chars:
                    return self._join(chosen)
                chosen.add(n)
                used += cost
        return self._join(chosen)

    def _join(self, chosen: set[int]) -> str:
        parts: list[str] = []
        previous = 0
        for n in sorted(chosen):
            if n > previous + 1:
                parts.append(f"[... lines {previous + 1}-{n - 1} omitted ...]")
            parts.append(self.numbered(n, n))
            previous = n
        if previous < len(self.lines):
            parts.append(f"[... lines {previous + 1}-{len(self.lines)} omitted ...]")
        return "\n".join(parts)
