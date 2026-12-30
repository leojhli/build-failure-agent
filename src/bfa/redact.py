"""Remove things that look like credentials.

Applied to everything the model reads and to everything that is posted. GitHub masks
registered secrets in logs, but not ones a program derives, decodes or prints itself.
"""

from __future__ import annotations

import re

MASK = "[REDACTED]"

_WHOLE = [
    re.compile(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S
    ),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\bAIza[A-Za-z0-9_-]{35}"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"),
]
_URL_PASSWORD = re.compile(r"(\b[a-z][a-z0-9+.-]{1,20}://[^\s:/@]{1,100}:)[^\s@/]{1,200}(@)", re.I)
_BEARER = re.compile(r"(\b(?:bearer|basic)\s+)[A-Za-z0-9._~+/=-]{16,}", re.I)
# Only literal values of 8+ characters, so `token = get_token()` stays readable.
_ASSIGNED = re.compile(
    r"((?:password|passwd|secret|api[_-]?key|access[_-]?key|auth[_-]?token)[\"']?\s*[:=]\s*[\"']?)"
    r"[A-Za-z0-9_+/=-]{8,}(?![A-Za-z0-9_(.\[])",
    re.I,
)


def redact(text: str) -> str:
    for pattern in _WHOLE:
        # Keep the line count, so line numbers quoted elsewhere still match.
        text = pattern.sub(lambda m: MASK + "\n" * m.group().count("\n"), text)
    text = _URL_PASSWORD.sub(rf"\1{MASK}\2", text)
    text = _BEARER.sub(rf"\1{MASK}", text)
    return _ASSIGNED.sub(rf"\1{MASK}", text)
