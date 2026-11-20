r"""The run record: `runs\<YYYY-MM-DD_HHMM>\events.jsonl` and each session's files.

Writes retry and never kill the program; reads share, so a reader never blocks the writer.
"""
import datetime
import json
import os
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNS = os.path.join(ROOT, "runs")
EVENTS = "events.jsonl"
WRITING = threading.Lock()


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def retry(fn, tries=50, wait=0.2):
    """Runs `fn` until it stops raising OSError (a reader holding the file); gives up quietly."""
    for i in range(tries):
        try:
            return fn()
        except OSError as e:
            if i == tries - 1:
                print(f"{now()} record write gave up: {e}", file=sys.stderr)
                return None
            time.sleep(wait)


def new_run():
    os.makedirs(RUNS, exist_ok=True)
    base = datetime.datetime.now().strftime("%Y-%m-%d_%H%M")
    name, n = base, 2
    while os.path.exists(os.path.join(RUNS, name)):
        name, n = f"{base}_{n}", n + 1
    os.makedirs(os.path.join(RUNS, name))
    return name


def path(run, name):
    return os.path.join(RUNS, run, name)


def event(run, kind, **fields):
    """Appends one event; True once it is written, False if every try failed."""
    line = json.dumps({"t": now(), "event": kind, **fields}, ensure_ascii=False) + "\n"

    def write():
        with open(path(run, EVENTS), "a", encoding="utf-8") as f:
            f.write(line)
        return True
    with WRITING:  # the run's thread and the page's Note both append: one line at a time
        return bool(retry(write))


def write_text(run, name, text):
    def write():
        with open(path(run, name), "w", encoding="utf-8") as f:
            f.write(text)
    retry(write)


def read_text(run, name):
    try:
        with open(path(run, name), encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return None


def latest_run():
    if not os.path.isdir(RUNS):
        return None
    runs = [d for d in os.listdir(RUNS) if os.path.isfile(path(d, EVENTS))]
    return max(runs, key=lambda d: os.path.getmtime(path(d, EVENTS)), default=None)


def read_events(run):
    text = read_text(run, EVENTS) or ""
    out = []
    for line in text.splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            pass  # a line half written while we read
    return out


def fold(events):
    """The run's state from its events: when it started, whether it finished, each ticket's state."""
    run = {"started": None, "finished": None, "stopped": None, "tickets": {}, "order": [],
           "notes": 0, "last_note": None}
    for e in events:
        kind, nn = e.get("event"), e.get("ticket")
        if kind == "run started":
            run["started"] = e["t"]
            review_off, clicks_off = set(e.get("review_off", [])), set(e.get("clicks_off", []))
            for n in e.get("tickets", []):
                run["tickets"][n] = {"state": "WAITING", "review": n not in review_off, "clicks": n not in clicks_off}
                run["order"].append(n)
        elif kind == "ticket started":
            t = run["tickets"].setdefault(nn, {"review": True, "clicks": True})
            t.update(state="RUNNING", title=e.get("title"), file=e.get("file"), started=e["t"], checks=[])
            for k in ("review", "clicks"):  # the ticks it was started with, locked from here
                if k in e:
                    t[k] = e[k]
        elif kind in ("tick", "build tick"):  # "build tick": runs recorded before the Review and Clicks ticks
            t, which = run["tickets"].get(nn), e.get("tick", "build")
            if t and t["state"] in ("WAITING", "LEFT OUT"):
                if which == "build":
                    t["state"] = "WAITING" if e.get("on") else "LEFT OUT"
                elif which in ("review", "clicks"):
                    t[which] = bool(e.get("on"))
        elif kind in ("ticket skipped", "ticket blocked"):
            run["tickets"].setdefault(nn, {}).update(
                state="SKIPPED" if kind == "ticket skipped" else "STOPPED",
                title=e.get("title"), failed=[e.get("why", "")], finished=e["t"])
        elif kind == "session ended":
            run["tickets"][nn].update(reply_file=e.get("reply_file"), exit=e.get("exit"))
        elif kind == "check":
            run["tickets"][nn].setdefault("checks", []).append(
                {"name": e["check"], "passed": e["passed"], "detail": e.get("detail", "")})
        elif kind == "ticket finished":
            run["tickets"][nn].update(state=e["state"], failed=e.get("failed", []),
                                      seconds=e.get("seconds"), finished=e["t"])
        elif kind == "run stopped":
            run["stopped"] = {"t": e["t"], "why": e.get("why", "")}
        elif kind == "run finished":
            run["finished"] = e["t"]
        elif kind == "note":
            run["notes"] += 1
            run["last_note"] = {"t": e["t"], "ticket": nn}
    return run


def running_ticket(run):
    """The folded run's ticket in its session now, or None."""
    return next((nn for nn in run["order"] if run["tickets"].get(nn, {}).get("state") == "RUNNING"), None)
