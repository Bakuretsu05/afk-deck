"""Reads a session's `--output-format stream-json` lines."""
import json
from dataclasses import dataclass

from deck import account


@dataclass
class Stream:
    session_id: str = None
    reply: str = None
    is_error: bool = False
    usage: dict = None  # the latest rate_limit_event's windows (account.usage)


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
    u = account.usage(obj)
    if u:
        s.usage = u
    return obj


def read_stream(lines):
    s = Stream()
    for raw in lines:
        read_line(s, raw)
    return s
