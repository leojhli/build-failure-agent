"""Split a document into blocks: heading, paragraph, list, quote and code."""

import re
from dataclasses import dataclass, field

_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*$")
_ITEM = re.compile(r"^(\s*)(?:[-*]|(\d+)\.)\s+(.*)$")


@dataclass
class Block:
    kind: str
    text: str = ""
    level: int = 0
    items: list = field(default_factory=list)
    info: str = ""


def parse(source):
    lines = source.expandtabs(4).splitlines()
    blocks = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
        elif line.startswith("```"):
            i, block = _code(lines, i)
            blocks.append(block)
        elif match := _HEADING.match(line):
            blocks.append(Block("heading", match[2], level=len(match[1])))
            i += 1
        elif line.startswith(">"):
            i, block = _quote(lines, i)
            blocks.append(block)
        elif _ITEM.match(line):
            i, block = _list(lines, i)
            blocks.append(block)
        else:
            i, block = _paragraph(lines, i)
            blocks.append(block)
    return blocks


def _code(lines, i):
    info = lines[i][3:].strip()
    body = []
    i += 1
    while i < len(lines) and not lines[i].startswith("```"):
        body.append(lines[i])
        i += 1
    return i + 1, Block("code", "\n".join(body), info=info)


def _quote(lines, i):
    body = []
    while i < len(lines) and lines[i].startswith(">"):
        body.append(lines[i][1:].removeprefix(" "))
        i += 1
    return i, Block("quote", "\n".join(body))


def _list(lines, i):
    ordered = bool(_ITEM.match(lines[i])[2])
    items = []
    while i < len(lines) and (match := _ITEM.match(lines[i])):
        items.append((len(match[1]) // 2, match[3]))
        i += 1
    return i, Block("ordered" if ordered else "bullets", items=items)


def _paragraph(lines, i):
    body = []
    while i < len(lines) and lines[i].strip() and not _starts_block(lines[i]):
        body.append(lines[i].strip())
        i += 1
    return i, Block("paragraph", " ".join(body))


def _starts_block(line):
    return bool(line.startswith(("```", ">")) or _HEADING.match(line) or _ITEM.match(line))
