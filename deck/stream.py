"""Reads a session's `--output-format stream-json` lines."""
import json
import re
from dataclasses import dataclass


@dataclass
class Stream:
    session_id: str = None
    reply: str = None
    is_error: bool = False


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
    if obj.get("type") == "result":
        s.reply = obj.get("result")
        s.is_error = bool(obj.get("is_error"))
    return obj


def read_stream(lines):
    s = Stream()
    for raw in lines:
        read_line(s, raw)
    return s


# A fix session's stages, in order; it starts at the first and never goes back (the last is the program's).
FIX_STAGES = ("Reading what failed", "Fixing", "Reviewing the fix", "Committing", "Checks again")
_FIX_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
_GIT_COMMIT = re.compile(r"""\bgit(?:\s+-[Cc]\s+(?:"[^"]*"|'[^']*'|\S+)|\s+--?[\w-]+(?:=\S+)?)*\s+commit\b""")


def fix_stage(obj, current=FIX_STAGES[0]):
    """The fix session's stage after the stream line `obj` (parsed): `current`, or a later one its tool
    calls reach (an edit: Fixing; /code-review: Reviewing the fix; `git commit`: Committing)."""
    content = ((obj or {}).get("message") or {}).get("content") if (obj or {}).get("type") == "assistant" else None
    best = FIX_STAGES.index(current) if current in FIX_STAGES else 0
    for part in content if isinstance(content, list) else []:
        if not isinstance(part, dict) or part.get("type") != "tool_use":
            continue
        name, inp = str(part.get("name", "")), part.get("input")
        inp = inp if isinstance(inp, dict) else {}
        stage = ("Fixing" if name in _FIX_TOOLS
                 else "Reviewing the fix" if name == "Skill" and str(inp.get("skill", "")).split(":")[-1] == "code-review"
                 else "Committing" if name in ("Bash", "PowerShell") and _GIT_COMMIT.search(str(inp.get("command", "")))
                 else None)
        if stage:
            best = max(best, FIX_STAGES.index(stage))
    return FIX_STAGES[best]


class Tail:
    """The complete lines a file gains from byte `offset` on, read with sharing so the session writing it
    is never blocked; a line still being written waits for its end (or for `final`)."""

    def __init__(self, path, offset=0):
        self.path, self.pos, self.buf = path, offset, b""

    def lines(self, final=False):
        try:
            with open(self.path, "rb") as f:
                f.seek(self.pos)
                data = f.read()
        except OSError:
            data = b""
        self.pos += len(data)
        *done, self.buf = (self.buf + data).split(b"\n")
        if final and self.buf.strip():
            done.append(self.buf)
            self.buf = b""
        return [d.decode("utf-8", errors="replace").rstrip("\r") for d in done]
