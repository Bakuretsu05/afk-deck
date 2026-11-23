"""Who is logged in (`~/.claude.json` `oauthAccount.emailAddress`) and the account's 5-hour and weekly
use, read from a session's `rate_limit_event` lines."""
import json
import math
import os
import threading

CLAUDE_JSON = os.path.join(os.path.expanduser("~"), ".claude.json")
CREDENTIALS = os.path.join(os.path.expanduser("~"), ".claude", ".credentials.json")
WINDOWS = ("five_hour", "seven_day")


def usage(obj):
    """A `rate_limit_event`'s windows as {"five_hour": {"percent", "resets"}, "seven_day": ...}, each None
    when the event lacks it; None for any other line. `resets` is Unix seconds."""
    if not isinstance(obj, dict) or obj.get("type") != "rate_limit_event":
        return None
    windows = (obj.get("rate_limit_info") or {}).get("unifiedWindows")
    if not isinstance(windows, dict):
        return None
    out = {}
    for name in WINDOWS:
        w = windows.get(name)
        try:
            # Rounded down, so 100 (the wait color) means full; the inner round drops float noise (0.29 * 100).
            pct = math.floor(round(float(w["utilization"]) * 100, 6))
            out[name] = {"percent": pct, "resets": int(w["resetsAt"])}
        except (TypeError, KeyError, ValueError):
            out[name] = None
    return out if any(out.values()) else None


def limit_reset(obj):
    """When a `rate_limit_event`'s limit resets (Unix seconds): its `resetsAt` when it says `rejected`,
    else the latest reset of a window at 100%; None when nothing is at its limit or for any other line."""
    if not isinstance(obj, dict) or obj.get("type") != "rate_limit_event":
        return None
    info = obj.get("rate_limit_info") or {}
    if not isinstance(info, dict):
        return None
    try:
        if info.get("status") == "rejected" and info.get("resetsAt"):
            return int(info["resetsAt"])
    except (TypeError, ValueError):
        pass
    full = []
    for w in (info.get("unifiedWindows") or {}).values():
        try:
            if float(w["utilization"]) >= 1:
                full.append(int(w["resetsAt"]))
        except (TypeError, KeyError, ValueError):
            pass
    return max(full) if full else None


class Login:
    """The current account, read again only when the file's write time or size changes (it is large and
    the page asks every 2 seconds). A file half written by `/login` keeps the last account read."""

    def __init__(self, path=CLAUDE_JSON, credentials=CREDENTIALS):
        self.path = path
        self.credentials = credentials
        self.seen = None
        self.email = None
        self.lock = threading.Lock()  # the page's requests and the run's login watcher both ask

    def current(self):
        with self.lock:
            return self._read()

    def stamp(self):
        """The login as a comparable value: the account and the write time of the credentials file, which
        every `/login` rewrites (the same account logged in again changes it too)."""
        with self.lock:
            email = self._read()
        try:
            written = os.stat(self.credentials).st_mtime_ns
        except OSError:
            written = None
        return email, written

    def _read(self):
        try:
            st = os.stat(self.path)
        except OSError:
            self.seen, self.email = None, None
            return None
        seen = (st.st_mtime_ns, st.st_size)
        if seen != self.seen:
            try:
                with open(self.path, encoding="utf-8-sig") as f:  # a byte-order mark is read past
                    data = json.load(f)
            except (OSError, ValueError):
                return self.email  # mid-write: try again on the next look
            self.seen = seen
            acct = data.get("oauthAccount") if isinstance(data, dict) else None
            self.email = acct.get("emailAddress") if isinstance(acct, dict) else None
        return self.email
