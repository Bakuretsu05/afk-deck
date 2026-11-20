"""Reads a session's `--output-format stream-json` lines."""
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


@dataclass
class Stream:
    session_id: str = None
    reply: str = None
    is_error: bool = False
    usage: dict = None  # the latest rate_limit_event's windows (account.usage)
    limit: str = None  # the latest usage limit message, from any result line, not only the last
    resets: int = None  # when the limit resets (Unix seconds), from the latest rate_limit_event naming one
    login: str = None  # the latest refused login's message (401/403 or a login message, not Cloudflare)
    offline: str = None  # the latest lost connection's message (a network error, overloaded, or Cloudflare)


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
    if obj.get("type") == "result":
        s.reply = obj.get("result")
        s.is_error = bool(obj.get("is_error"))
        if is_limit(obj):
            s.limit = str(obj.get("result") or "usage limit")
        elif is_login(obj):
            s.login = str(obj.get("result") or "login refused")
        elif is_offline(obj):
            s.offline = str(obj.get("result") or "no connection")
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
