"""Reads a session's `--output-format stream-json` lines."""
import json
import re
from dataclasses import dataclass

from deck import account

# A usage limit's message; only an error result counts, as a finished reply may quote it.
LIMIT_TEXT = re.compile(r"hit your .*limit", re.IGNORECASE)


@dataclass
class Stream:
    session_id: str = None
    reply: str = None
    is_error: bool = False
    usage: dict = None  # the latest rate_limit_event's windows (account.usage)
    limit: str = None  # the latest result line that is a usage limit, in any result line, not only the last
    resets: int = None  # when the limit resets (Unix seconds), from the latest rate_limit_event naming one


def is_limit(obj):
    """A result line with status 429, or an error result saying "hit your ... limit"."""
    return obj.get("api_error_status") == 429 or (
        bool(obj.get("is_error")) and bool(LIMIT_TEXT.search(str(obj.get("result") or ""))))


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
        if is_limit(obj):
            s.limit = str(obj.get("result") or "usage limit")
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
