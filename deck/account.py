"""Who is logged in (`~/.claude.json` `oauthAccount.emailAddress`) and the account's 5-hour and weekly
use, read from a session's `rate_limit_event` lines."""
import json
import math
import os
import threading

CLAUDE_JSON = os.path.join(os.path.expanduser("~"), ".claude.json")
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


class Login:
    """The current account, read again only when the file's write time or size changes (it is large and
    the page asks every 2 seconds). A file half written by `/login` keeps the last account read."""

    def __init__(self, path=CLAUDE_JSON):
        self.path = path
        self.stamp = None
        self.email = None
        self.lock = threading.Lock()  # the page's requests and the run's login watcher both ask

    def current(self):
        with self.lock:
            return self._read()

    def _read(self):
        try:
            st = os.stat(self.path)
        except OSError:
            self.stamp, self.email = None, None
            return None
        stamp = (st.st_mtime_ns, st.st_size)
        if stamp != self.stamp:
            try:
                with open(self.path, encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError):
                return self.email  # mid-write: try again on the next look
            self.stamp = stamp
            acct = data.get("oauthAccount") if isinstance(data, dict) else None
            self.email = acct.get("emailAddress") if isinstance(acct, dict) else None
        return self.email
