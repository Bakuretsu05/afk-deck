"""Reads a session's `--output-format stream-json` lines."""
import json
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
