"""Reads a session's `--output-format stream-json` lines: its id, its final reply, its stage and the
latest tool it called."""
import json
import re
from dataclasses import dataclass

# The stages in the order a ticket goes through them; the stage never goes back.
STAGES = ("Reading", "Building", "Reviewing", "Clicking", "Committing", "Checks")
BUILD_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
CHROME = "mcp__claude-in-chrome__"
SHELLS = ("Bash", "PowerShell")
# `git commit`, also with options before it (`git -C "<repo>" commit`, `git -c k=v commit`).
GIT_COMMIT = re.compile(r"""\bgit(?:\s+-[Cc]\s+(?:"[^"]*"|'[^']*'|\S+)|\s+--?[\w-]+(?:=\S+)?)*\s+commit\b""")
TOOL_TEXT = 200  # characters kept of the latest tool line
# What the tool line shows, the first of these its input has.
TOOL_KEYS = ("description", "command", "file_path", "notebook_path", "url", "pattern", "skill", "query",
             "path", "prompt")


@dataclass
class Stream:
    session_id: str = None
    reply: str = None
    is_error: bool = False
    stage: str = STAGES[0]
    tool: dict = None  # {"name": ..., "text": ...} of the latest tool called


def stage_of(name, inp):
    """The stage a tool call moves the session to, or None."""
    if name in BUILD_TOOLS:
        return "Building"
    if name == "Skill" and str(inp.get("skill", "")).split(":")[-1] == "code-review":
        return "Reviewing"
    if name.startswith(CHROME):
        return "Clicking"
    if name in SHELLS and GIT_COMMIT.search(str(inp.get("command", ""))):
        return "Committing"
    return None


def advance(s, stage):
    """Moves `s` to `stage` unless it is already there or further."""
    if stage and STAGES.index(stage) > STAGES.index(s.stage):
        s.stage = stage


def tool_line(name, inp):
    text = next((str(inp[k]) for k in TOOL_KEYS if inp.get(k)), "")
    text = (text.strip().splitlines() or [""])[0][:TOOL_TEXT]
    return {"name": name[len(CHROME):] if name.startswith(CHROME) else name, "text": text}


def read_line(s, raw):
    """Folds one stream line into `s`; returns the parsed object or None."""
    try:
        obj = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(obj, dict):
        return None
    if obj.get("session_id") and not s.session_id:
        s.session_id = obj["session_id"]
    kind = obj.get("type")
    if kind == "result":
        s.reply = obj.get("result")
        s.is_error = bool(obj.get("is_error"))
    elif kind == "assistant":
        content = (obj.get("message") or {}).get("content")
        for part in content if isinstance(content, list) else []:
            if isinstance(part, dict) and part.get("type") == "tool_use":
                name, inp = str(part.get("name", "")), part.get("input")
                inp = inp if isinstance(inp, dict) else {}
                advance(s, stage_of(name, inp))
                s.tool = tool_line(name, inp)
    return obj


def read_stream(lines):
    s = Stream()
    for raw in lines:
        read_line(s, raw)
    return s
