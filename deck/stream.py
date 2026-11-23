"""Reads a session's `--output-format stream-json` lines: its id, its final reply, its stage and the
latest tool it called."""
import json
import re
from dataclasses import dataclass

from deck import account

# A usage limit's message; only an error result counts, as a finished reply may quote it.
LIMIT_TEXT = re.compile(r"hit your .*limit", re.IGNORECASE)
# A Cloudflare page is the network, never the login (the old runner once waited 4.7 hours for a /login).
CLOUDFLARE = re.compile(r"cloudflare|Attention Required", re.IGNORECASE)
OFFLINE_TEXT = re.compile(r"Can't reach the API|ENOTFOUND|ECONNRESET|ETIMEDOUT|EAI_AGAIN|overloaded|"
                          r"Connection error|cloudflare|Attention Required", re.IGNORECASE)
LOGIN_TEXT = re.compile(r"Please run /login|Invalid API key|invalid x-api-key|OAuth token|authentication_error|"
                        r"Not logged in|token (has )?(expired|been revoked)", re.IGNORECASE)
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
    usage: dict = None  # the latest rate_limit_event's windows (account.usage)
    limit: str = None  # the latest usage limit message, from any result line, not only the last
    resets: int = None  # when the limit resets (Unix seconds), from the latest rate_limit_event naming one
    login: str = None  # the latest refused login's message (401/403 or a login message, not Cloudflare)
    offline: str = None  # the latest lost connection's message (a network error, overloaded, or Cloudflare)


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


def is_limit(obj):
    """A result line with status 429, or an error result saying "hit your ... limit"."""
    return obj.get("api_error_status") == 429 or (
        bool(obj.get("is_error")) and bool(LIMIT_TEXT.search(str(obj.get("result") or ""))))


def is_offline_text(text):
    return bool(OFFLINE_TEXT.search(text))


def is_login_text(text):
    return bool(LOGIN_TEXT.search(text)) and not CLOUDFLARE.search(text)


def is_offline(obj):
    """An error result naming a network error, overloaded, or a Cloudflare page."""
    return bool(obj.get("is_error")) and is_offline_text(str(obj.get("result") or ""))


def is_login(obj):
    """An error result with status 401 or 403 or a login message, and not a Cloudflare page."""
    text = str(obj.get("result") or "")
    return bool(obj.get("is_error")) and not CLOUDFLARE.search(text) and (
        obj.get("api_error_status") in (401, 403) or is_login_text(text))


def read_error_text(s, text):
    """A failed session's stderr: a refused login or a lost connection the stream did not name."""
    text = text or ""
    if s.limit or s.login or s.offline:
        return
    if is_login_text(text):
        s.login = text.strip()[-500:]
    elif is_offline_text(text):
        s.offline = text.strip()[-500:]


def interrupted(s, clean=False):
    """What stopped the session partway: "limit", "login", "offline", or None. A limit comes first (its
    wait follows the reset), then the login (a retry would be refused again), then the network. A session
    that ended `clean` (exit 0, its last result not an error) got past a passing login or network error."""
    if s.limit:
        return "limit"
    if clean:
        return None
    return "login" if s.login else "offline" if s.offline else None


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
        if is_limit(obj):
            s.limit = str(obj.get("result") or "usage limit")
        elif is_login(obj):
            s.login = str(obj.get("result") or "login refused")
        elif is_offline(obj):
            s.offline = str(obj.get("result") or "no connection")
    elif kind == "assistant":
        content = (obj.get("message") or {}).get("content")
        for part in content if isinstance(content, list) else []:
            if isinstance(part, dict) and part.get("type") == "tool_use":
                name, inp = str(part.get("name", "")), part.get("input")
                inp = inp if isinstance(inp, dict) else {}
                advance(s, stage_of(name, inp))
                s.tool = tool_line(name, inp)
    u = account.usage(obj)
    if u:
        s.usage = u
    r = account.limit_reset(obj)
    if r:
        s.resets = r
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
