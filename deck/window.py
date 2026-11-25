r"""The `/afk-deck` window: a Claude window that tells the phone and restarts the program if it died.

The program's side is `Window`: each look the window makes (`POST /api/window`) is remembered, and the
look's answer is the phone news since the window opened, given once each. The header's Phone status
reads `Window.status`.

The window's side is this module run as a command, from any folder (the skill passes the settings):

    <deck>\python\python.exe -B -m deck.window look  [settings.json]
    <deck>\python\python.exe -B -m deck.window watch [settings.json]

`look` starts the program and opens the page if it is not up, makes one look and prints the run in one
line. `watch` looks every LOOK_EVERY seconds and prints one line per piece of news: `PHONE: <text>` for
the phone, `RESTARTED: ...` when it found the program dead and started it again. It ends when the Claude
window that started it has closed, so a closed window stops looking and the header shows none.
"""
import datetime
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

LOOK_EVERY = 20  # seconds between the watcher's looks
OPEN_FOR = 60  # seconds a look keeps the window "open" in the header: three missed looks and it is none
PHONE = ("chrome", "second failure", "finish")  # what the phone is told (Windows is also told of a limit)
FALLBACK = {"chrome": "Paused: no Chrome. Open its Chrome window, then Carry on",
            "second failure": "Stopped: a ticket failed after its fix session", "finish": "Finished"}

OPEN, NONE, SILENT = "/afk-deck open", "no /afk-deck window", "silent at the limit"


def when(t):
    try:
        return datetime.datetime.fromisoformat(t).timestamp()
    except (TypeError, ValueError):
        return None


def phone_news(events, since):
    """The run's news for the phone written at or after `since` (Unix seconds), oldest first, each
    {"key", "what", "text", "t"}: a CHROME pause, a second failure and the finish. They are read from the
    Windows notices the program sent (the same words), and the second failure from its `notice due`."""
    out = []
    for e in events:
        kind, what = e.get("event"), e.get("what")
        if not ((kind == "notice" and what in ("chrome", "finish")) or
                (kind == "notice due" and what == "second failure")):
            continue
        t = when(e.get("t"))
        if t is None or t < since:
            continue
        out.append({"key": f"{e['t']}|{what}", "what": what, "t": e["t"],
                    "text": e.get("text") or FALLBACK[what]})
    return out


def at_limit(state):
    """Whether the account is at its usage limit now: a ticket waits on a limit, or a window shows 100%."""
    if any(t.get("badge") == "LIMIT" and (t.get("limit") or {}).get("what") == "limit"
           for t in state.get("tickets", [])):
        return True
    u = state.get("usage") or {}
    if u.get("account") and u.get("account") != state.get("account"):
        return False  # another account's numbers
    return any((u.get(k) or {}).get("percent", 0) >= 100 for k in ("five_hour", "seven_day"))


class Window:
    """What the program knows of the `/afk-deck` window: when it last looked, since when it has been open,
    and which news it has been given. Kept in memory: a restarted program learns it at the next look."""

    def __init__(self, clock=time.time):
        self.clock = clock
        self.seen = None  # the last look's time
        self.since = None  # when the window (re)opened: news before it is old news
        self.told = set()
        self.lock = threading.Lock()

    def is_open(self):
        return self.seen is not None and self.clock() - self.seen < OPEN_FOR

    def look(self, events):
        """A look: the window is there now. Returns the news it has not been given yet."""
        with self.lock:
            now = self.clock()
            if not self.is_open():
                self.since, self.told = now, set()
            self.seen = now
            news = [n for n in phone_news(events, self.since) if n["key"] not in self.told]
            self.told.update(n["key"] for n in news)
            return news

    def status(self, state):
        """The header's Phone status for the page's state."""
        if not self.is_open():
            return {"status": NONE, "seen": self.seen}
        return {"status": SILENT if at_limit(state) else OPEN, "seen": self.seen}


# ---- the window's side: a command the skill runs ----

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def settings_file(arg):
    """The settings file: the one given (absolute, or from the deck's folder), else deck-settings.json."""
    if not arg:
        return os.path.join(ROOT, "deck-settings.json")
    return arg if os.path.isabs(arg) else os.path.join(ROOT, arg)


def call(port, path, body=None, timeout=10):
    """The program's answer to GET (no body) or POST `path` as JSON, or None when it is not up."""
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data,
                                 headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError):
        return None


def start_program(settings, port, open_page=True):
    """Starts the program hidden, out of this window's job when Windows lets it (so closing the window
    never ends it), waits for its port, opens the page. True once it answers."""
    from deck import checks
    pythonw = os.path.join(ROOT, "python", "pythonw.exe")
    command = [pythonw, "-B", "-m", "deck", settings]
    base = checks.NO_WINDOW | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | 0x00000008  # DETACHED_PROCESS
    for flags in (base | 0x01000000, base):  # CREATE_BREAKAWAY_FROM_JOB first; refused, then without
        try:
            subprocess.Popen(command, cwd=ROOT, creationflags=flags, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
            break
        except OSError:
            continue
    else:
        return False
    for _ in range(80):
        if call(port, "/api/state") is not None:
            if open_page:
                os.startfile(f"http://127.0.0.1:{port}")
            return True
        time.sleep(0.25)
    return False


def one_line(state):
    """The run in one line, for the window."""
    run = state.get("run")
    if not run:
        return f"{state['workspace']}: no run yet"
    rows = [t for t in state["tickets"] if t.get("in_run") and t["badge"] != "LEFT OUT"]
    built = sum(t["badge"] in ("BUILT", "BUILT, NO REVIEW", "FIXED", "HELD") for t in rows)
    if run.get("finished"):
        what = "finished"
    elif state.get("running"):
        now = next((t for t in rows if t["badge"] in ("RUNNING", "FIXING", "LIMIT", "CHROME")), None)
        what = f"running, {now['number']} {now['badge']}" if now else "running"
    elif (run.get("carry") or {}).get("state") == "CHROME":
        what = "paused at CHROME"
    elif run.get("stopped"):
        what = f"stopped: {run['stopped'].get('why', '')}"
    else:
        what = "stopped"
    return f"{state['workspace']}: run {run['id']} {what}, {built} of {len(rows)} built"


def claude_window_pid():
    """The pid of the nearest `claude.exe` above this process (the window that started it), or None."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]
    k = ctypes.WinDLL("kernel32")
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snap = k.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    procs = {}
    try:
        e = Entry()
        e.dwSize = ctypes.sizeof(Entry)
        ok = k.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            procs[e.th32ProcessID] = (e.th32ParentProcessID, e.szExeFile.lower())
            ok = k.Process32NextW(snap, ctypes.byref(e))
    finally:
        k.CloseHandle(snap)
    pid, hops = os.getpid(), 0
    while pid in procs and hops < 20:
        pid, hops = procs[pid][0], hops + 1
        if procs.get(pid, (0, ""))[1] == "claude.exe":
            return pid
    return None


def ensure_up(settings, port, open_page=True):
    """"up" when the program answers, "started" once it was started, "failed" when it could not be."""
    if call(port, "/api/state") is not None:
        return "up"
    return "started" if start_program(settings, port, open_page) else "failed"


def main(argv):
    from deck.__main__ import load
    if not argv or argv[0] not in ("look", "watch"):
        print(__doc__)
        return 2
    settings = settings_file(argv[1] if len(argv) > 1 else None)
    _, ws, port = load([settings])
    if argv[0] == "look":
        up = ensure_up(settings, port)
        if up == "failed":
            print(f"AFK Deck did not start on {port}: see {os.path.join(ROOT, 'runs', 'program.log')}")
            return 1
        call(port, "/api/window", {})  # a look: the header shows the window open
        state = call(port, "/api/state")
        print(f"AFK Deck {'started, page opened' if up == 'started' else 'up'} on http://127.0.0.1:{port}")
        print(one_line(state) if state else "the page did not answer")
        return 0

    window = claude_window_pid()
    from deck.runner import alive
    while window is None or alive(window):
        up = ensure_up(settings, port, open_page=False)
        if up == "started":
            print(f"RESTARTED: AFK Deck had stopped; started it again on {port}", flush=True)
        elif up == "failed":
            print(f"DOWN: AFK Deck is not up on {port} and did not start", flush=True)
        answer = call(port, "/api/window", {}) or {}
        for n in answer.get("news", []):
            print(f"PHONE: {n['text']}", flush=True)
        time.sleep(LOOK_EVERY)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
