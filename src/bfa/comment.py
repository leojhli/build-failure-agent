"""Write the pull request comment.

The model has read text that strangers can write, so its words are treated as untrusted. They
must not be able to load an image, hide a link, mention people or command another bot.
"""

from __future__ import annotations

import re

from .github import MARKER
from .redact import redact
from .report import Context, Diagnosis, Result, Verification

MAX_DIFF_CHARS = 20_000
_INVISIBLE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff\x00-\x08\x0b-\x1f\x7f]")
_URL = re.compile(r"\b(?:[a-z][a-z0-9+.-]*://|www\.)[^\s<>`]+", re.I)
_MARKDOWN = re.compile(r"([\\\[\]*_~|#])")


def prose(text: str, limit: int = 1500) -> str:
    """Model text as plain words. Code in backticks survives; other formatting does not."""
    text = " ".join(_INVISIBLE.sub("", redact(text)).split())
    if len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0] + " ..."
    pieces = re.split(r"(`[^`]+`)", text)
    return "".join(p if i % 2 else _escape(p) for i, p in enumerate(pieces)).lstrip("/")


def _escape(text: str) -> str:
    # Show an address as code, so that it is visible in full and cannot be clicked.
    out, last = [], 0
    for match in _URL.finditer(text):
        out += [_escape_words(text[last : match.start()]), f"`{match.group()}`"]
        last = match.end()
    return "".join([*out, _escape_words(text[last:])])


def _escape_words(text: str) -> str:
    text = text.replace("`", "'").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = _MARKDOWN.sub(r"\\\1", text)
    # An empty HTML comment stops @name from notifying anyone, and still reads as @name.
    return text.replace("@", "@<!-- -->")


def code(text: str, limit: int = 300) -> str:
    text = " ".join(_INVISIBLE.sub("", redact(text)).split()).replace("`", "'")
    return f"`{text[:limit]}`" if text else ""


def block(text: str, language: str = "") -> str:
    text = _INVISIBLE.sub("", redact(text)).rstrip("\n")
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}{language}\n{text}\n{fence}"


def render(context: Context, result: Result, verification: Verification | None) -> str:
    diagnosis, stats = result.diagnosis, result.stats
    if diagnosis is None:
        body = [
            "### Build failed: no cause found",
            f"The agent stopped without an answer ({code(stats.outcome)}).",
        ]
    else:
        body = _diagnosis(diagnosis, verification)
    link = context.run_url if context.run_url.startswith("https://") else ""
    jobs = ", ".join(code(name, 80) for name in context.failed_jobs[:5])
    details = [
        f"[Failed run]({link})" if link else "",
        f"jobs: {jobs}" if jobs else "",
        f"commit {code(context.head_sha[:10])}" if context.head_sha else "",
        f"{code(stats.model)}, {stats.turns} turns, {stats.seconds:.0f} s, ${stats.cost_usd:.3f}",
    ]
    footer = " · ".join(filter(None, details))
    note = "Written by a language model that can only read. Check it before acting on it."
    return "\n\n".join([MARKER, *body, f"<sub>{footer}<br>{note}</sub>"]) + "\n"


def _diagnosis(diagnosis: Diagnosis, verification: Verification | None) -> list[str]:
    place = ""
    if diagnosis.file:
        spot = diagnosis.file + (f":{diagnosis.line}" if diagnosis.line else "")
        place = f" in {code(spot)}"
    confidence = diagnosis.confidence if diagnosis.confidence in {"high", "medium"} else "low"
    parts = [
        f"### Build failed: {prose(diagnosis.summary, 300)}",
        f"**Likely cause**{place} ({confidence} confidence)\n\n{prose(diagnosis.root_cause)}",
    ]
    if diagnosis.evidence:
        rows = []
        for item in diagnosis.evidence:
            where = "log" if item.source == "log" else code(item.path or "")
            rows.append(f"- {where} line {item.line}: {code(item.quote)}")
        parts.append("**Evidence**\n\n" + "\n".join(rows))
    parts.append("**Suggested fix**\n\n" + prose(diagnosis.fix_explanation))
    if diagnosis.diff:
        parts += _fix(diagnosis, verification)
    return parts


def _fix(diagnosis: Diagnosis, verification: Verification | None) -> list[str]:
    status = verification.status if verification else "missing"
    if status == "failed":
        detail = verification.detail if verification else ""
        return [
            "The agent also wrote a patch, but it is not shown because it did not work: "
            + prose(detail, 300)
        ]
    if status == "passed":
        label = "Tested in a sandbox: the tests failed without this patch and pass with it."
    else:
        reason = prose(verification.detail, 300) if verification else "No sandbox was set up."
        label = f"**Not tested.** {reason}"
    diff = diagnosis.diff
    if len(diff) > MAX_DIFF_CHARS:
        return [label, "The patch is too long to show here. It is in the run's artifacts."]
    return [label, *(f"> {note}" for note in diagnosis.notes), block(diff, "diff")]
