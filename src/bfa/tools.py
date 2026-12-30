"""The tools offered to the model. All only read; submit_diagnosis ends the run."""

from __future__ import annotations

from typing import Any

from .logs import Log
from .workspace import ToolError, Workspace, clip

CATEGORIES = [
    "code_bug", "test_bug", "config", "dependency", "workflow", "environment", "flaky", "unknown",
]  # fmt: skip

_STR = {"type": "string"}
_INT = {"type": "integer"}


def _tool(name: str, description: str, required: dict[str, Any], optional: dict[str, Any]) -> Any:
    return {
        "name": name,
        "description": description,
        "input_schema": {
            "type": "object",
            "properties": required | optional,
            "required": list(required),
            "additionalProperties": False,
        },
    }


_REGEX = {"type": "string", "description": "Regular expression, matched line by line."}
_PATH = {"type": "string", "description": "Path relative to the repository root."}
_GLOB = {"type": "string", "description": "Filter such as *.py, matched on name or path."}

LOG_TOOLS = [
    _tool(
        "search_log",
        "Find lines of the build log that match a regular expression, ignoring case.",
        {"pattern": _REGEX},
        {},
    ),
    _tool(
        "read_log",
        "Read up to 400 lines of the build log. Use it for parts omitted from the first message.",
        {"start_line": _INT, "end_line": _INT},
        {},
    ),
]
CODE_TOOLS = [
    _tool(
        "view_change",
        "Show the diff this build was testing: the pull request, or the pushed commit. "
        "The cause is often here, but it can also be older code that the change exposed.",
        {},
        {"path": _PATH},
    ),
    _tool("list_files", "List files in the repository.", {}, {"path": _PATH, "glob": _GLOB}),
    _tool(
        "read_file",
        "Read a file with line numbers, up to 400 lines per call.",
        {"path": _PATH},
        {"start_line": _INT, "end_line": _INT},
    ),
    _tool(
        "search_code",
        "Search file contents. Returns path:line: text.",
        {"pattern": _REGEX},
        {"path": _PATH, "glob": _GLOB, "ignore_case": {"type": "boolean"}},
    ),
    _tool(
        "recent_commits",
        "List recent commits with the files each one changed.",
        {},
        {"limit": _INT, "path": _PATH},
    ),
    _tool("show_commit", "Show one commit's diff.", {"sha": _STR}, {"path": _PATH}),
]

_NULL_STR = {"type": ["string", "null"]}
_NULL_INT = {"type": ["integer", "null"]}


def _object(properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


SUBMIT_TOOL: dict[str, Any] = {
    "name": "submit_diagnosis",
    "description": "Give the final answer. Call this exactly once, by itself, when done.",
    "strict": True,
    "input_schema": _object(
        {
            "summary": {"type": "string", "description": "The cause in one sentence."},
            "root_cause": {
                "type": "string",
                "description": "Why the build failed: the defect and how it leads to the error "
                "in the log. Two to five plain sentences.",
            },
            "category": {"type": "string", "enum": CATEGORIES},
            "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
            "file": _NULL_STR
            | {"description": "File holding the defect, which may differ from where it surfaced."},
            "line": _NULL_INT | {"description": "Line of the defect in that file."},
            "symbol": _NULL_STR | {"description": "Function, class or key holding the defect."},
            "evidence": {
                "type": "array",
                "description": "One to five short quotes that support the cause.",
                "items": _object(
                    {
                        "source": {"type": "string", "enum": ["log", "file"]},
                        "path": _NULL_STR | {"description": "Null when the source is the log."},
                        "line": _INT,
                        "quote": {
                            "type": "string",
                            "description": "Text copied exactly from that one line.",
                        },
                    }
                ),
            },
            "fix_explanation": {
                "type": "string",
                "description": "What to change and why. Say so if no code change would help.",
            },
            "edits": {
                "type": "array",
                "description": "The smallest change that fixes the cause. Empty if you cannot "
                "give one from code you have read.",
                "items": _object(
                    {
                        "path": _PATH,
                        "old_text": {
                            "type": "string",
                            "description": "Exact text to replace, without line numbers. It must "
                            "occur once in the file. Empty only when adding a new file.",
                        },
                        "new_text": _STR,
                    }
                ),
            },
        }
    ),
}


def check_input(schema: dict[str, Any], value: Any, where: str = "input") -> None:
    """Check a tool input against the small part of JSON Schema used above."""
    kinds = schema.get("type")
    kinds = kinds if isinstance(kinds, list) else [kinds]
    actual = {
        str: "string", bool: "boolean", int: "integer", dict: "object", list: "array",
        type(None): "null",
    }.get(type(value))  # fmt: skip
    if actual not in kinds:
        raise ToolError(f"{where} must be {' or '.join(map(str, kinds))}")
    if "enum" in schema and value not in schema["enum"]:
        raise ToolError(f"{where} must be one of {', '.join(schema['enum'])}")
    if isinstance(value, dict):
        for key in schema["required"]:
            if key not in value:
                raise ToolError(f"{where} is missing {key!r}")
        for key, item in value.items():
            if key not in schema["properties"]:
                raise ToolError(f"{where} has an unknown field {key!r}")
            check_input(schema["properties"][key], item, key)
    if isinstance(value, list):
        for item in value:
            check_input(schema["items"], item, where)


class Toolbox:
    """Runs the read-only tools. Without a workspace, only the diagnosis can be submitted."""

    def __init__(self, log: Log, workspace: Workspace | None, change: str | None) -> None:
        self.log = log
        self.workspace = workspace
        self.change = change
        self.definitions = [*LOG_TOOLS, *CODE_TOOLS, SUBMIT_TOOL] if workspace else [SUBMIT_TOOL]
        self._schemas = {t["name"]: t["input_schema"] for t in self.definitions}

    def validate(self, name: str, args: Any) -> None:
        if name not in self._schemas:
            raise ToolError(f"there is no tool {name!r}")
        check_input(self._schemas[name], args)

    def run(self, name: str, args: dict[str, Any]) -> str:
        self.validate(name, args)
        workspace = self.workspace
        if workspace is None:
            raise ToolError("only submit_diagnosis is available")
        if name == "search_log":
            try:
                hits = self.log.search(args["pattern"])
            except ValueError as error:
                raise ToolError(str(error)) from None
            return "\n".join(self.log.numbered(n, n) for n in hits) or "no matches"
        if name == "read_log":
            start = max(1, args["start_line"])
            text = self.log.numbered(start, min(args["end_line"], start + 399))
            return clip(text) or f"the log has {len(self.log.lines)} lines"
        if name == "view_change":
            return self._view_change(workspace, args.get("path"))
        # The remaining names match a Workspace method, and validate() has limited which.
        return str(getattr(workspace, name)(**args))

    def _view_change(self, workspace: Workspace, path: str | None) -> str:
        if self.change is None:
            return workspace.show_commit(workspace._git(["rev-parse", "HEAD"]).strip(), path)
        if path is None:
            return clip(self.change)
        wanted = workspace.resolve(path).relative_to(workspace.root).as_posix()
        sections = ("\n" + self.change).split("\ndiff --git ")[1:]
        kept = [
            "diff --git " + s
            for s in sections
            if f" b/{wanted}" in s.split("\n", 1)[0] or s.startswith(f"a/{wanted} ")
        ]
        return clip("\n".join(kept)) or f"{path} is not part of this change"
