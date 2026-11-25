r"""The run record: `runs\<YYYY-MM-DD_HHMM>\events.jsonl` and each session's files.

Writes retry and never kill the program; reads share, so a reader never blocks the writer.
"""
import datetime
import json
import os
import sys
import threading
import time

from deck.stream import FIX_STAGES, STAGES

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


WRITING = threading.Lock()  # the run's thread and its login watcher both write events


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


def runs_newest_first():
    if not os.path.isdir(RUNS):
        return []
    runs = [d for d in os.listdir(RUNS) if os.path.isfile(path(d, EVENTS))]
    return sorted(runs, key=lambda d: os.path.getmtime(path(d, EVENTS)), reverse=True)


def latest_run():
    return next(iter(runs_newest_first()), None)


def last_usage():
    """The last `usage` event of the newest run that has one, with `seen` its time; None if none has."""
    for run in runs_newest_first():
        found = [e for e in read_events(run) if e.get("event") == "usage"]
        if found:
            e = found[-1]
            return {"five_hour": e.get("five_hour"), "seven_day": e.get("seven_day"),
                    "account": e.get("account"), "seen": e.get("t")}
    return None


def read_events(run):
    text = read_text(run, EVENTS) or ""
    out = []
    for line in text.splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            pass  # a line half written while we read
    return out


# A ticket's waits, each shown LIMIT with what it waits for, and the events that end them.
WAITS = {"limit": "limit", "login refused": "login", "no connection": "offline"}
WAITS_OVER = {"limit over": "limit", "login over": "login", "no connection over": "offline"}


def mend(run):
    """Closes a last line a crash cut short (no newline at its end), so the next event starts on a line
    of its own. A cut line that does not parse is skipped by every reader and recorded in a "torn line
    skipped" event; returns its text, or None."""
    p = path(run, EVENTS)
    try:
        with open(p, "rb") as f:
            data = f.read()
    except OSError:
        return None
    if not data or data.endswith(b"\n"):
        return None

    def close():
        with open(p, "ab") as f:
            f.write(b"\n")
    retry(close)
    torn = data[data.rfind(b"\n") + 1:]
    try:
        json.loads(torn)
        return None  # cut just before its newline: a whole event
    except ValueError:
        pass
    text = torn.decode("utf-8", errors="replace")
    event(run, "torn line skipped", text=text[:200], bytes=len(torn))
    return text


def last_time(events):
    """The time of the last event the run wrote (not one a restart wrote while mending), or None."""
    return next((e["t"] for e in reversed(events) if e.get("t") and e.get("event") != "torn line skipped"), None)


# Events that may name a ticket the fold has not seen yet.
MAKES_TICKET = ("ticket started", "ticket skipped", "ticket blocked", "chrome missing", "note", "chrome check")


def fold(events):
    """The run's state from its events: when it started, whether it finished, each ticket's state.

    A ticket's `tries` are its sessions that ended in a stop or a finish and its re-checks, each with
    its time, state and what failed."""
    run = {"started": None, "finished": None, "stopped": None, "stopping": None, "tickets": {}, "order": [],
           "notices": [], "notes": 0, "last_note": None, "chrome": None,
           "ending": None, "click_pass": None, "summary": None, "model": None}
    for e in events:
        kind, nn = e.get("event"), e.get("ticket")
        if nn is not None and nn not in run["tickets"] and kind not in MAKES_TICKET:
            continue  # a session that is no ticket (the click pass, the summary), or a ticket not in this run
        if kind == "run started":
            run["started"] = e["t"]
            review_off, clicks_off = set(e.get("review_off", [])), set(e.get("clicks_off", []))
            run["model"] = e.get("model")  # the run's default model and effort (none before ticket 17)
            own = e.get("own") or {}
            for n in e.get("tickets", []):
                run["tickets"][n] = {"state": "WAITING", "review": n not in review_off, "clicks": n not in clicks_off,
                                     "own": dict(own.get(n) or {})}
                run["order"].append(n)
        elif kind == "ticket started":
            t = run["tickets"].setdefault(nn, {"review": True, "clicks": True})
            t.update(state="RUNNING", title=e.get("title"), file=e.get("file"), started=e["t"], checks=[],
                     rechecking=False)
            if not e.get("carried_on"):  # a ticket carried on keeps its stages and sessions
                t.update(stages=[], sessions=0)
            t.setdefault("tries", [])
            for k in ("review", "clicks", "session_id", "model", "effort"):  # what it was started with, locked from here
                if k in e:
                    t[k] = e[k]
        elif kind == "session id":
            run["tickets"][nn]["session_id"] = e.get("session_id")
        elif kind == "stop asked":
            run["stopping"] = e["t"]
        elif kind in ("click pass started", "summary started"):  # the end of the run, after the last ticket
            run["ending"] = "Click pass" if kind == "click pass started" else "Summary"
        elif kind in ("click pass ended", "click pass skipped"):
            run["ending"] = None
            run["click_pass"] = {"done": e.get("done", []), "left": e.get("left", e.get("tickets", [])),
                                 "skipped": kind == "click pass skipped"}
        elif kind == "summary ended":
            run["ending"] = None
            run["summary"] = {"t": e["t"], "written": bool(e.get("summary")), "notes": bool(e.get("notes")),
                              "notes_file": e.get("notes_file")}
        elif kind == "chrome check":  # the header's Chrome status and the Browsers panel: the latest check
            run["chrome"] = {"t": e["t"], "ok": bool(e.get("ok")), "account": e.get("account"),
                             "listed": e.get("listed", []), "error": e.get("error")}
        elif kind == "chrome missing":  # paused for Chrome, its work kept: Carry on checks again
            t = run["tickets"].setdefault(nn, {})
            t.update(state="CHROME", failed=[e.get("why", "")], finished=e["t"])
            if e.get("seconds") is not None:
                t["seconds"] = e["seconds"]
            if e.get("session_id"):
                t["session_id"] = e["session_id"]
        elif kind == "ticket stopped":
            t = run["tickets"][nn]
            t.update(state="STOPPED", failed=[e.get("why", "")], seconds=e.get("seconds"), finished=e["t"])
            if e.get("session_id"):
                t["session_id"] = e["session_id"]
            t.setdefault("tries", []).append(_try(t, e, "STOPPED", [e.get("why", "")]))
        elif kind == "fix started":
            t = run["tickets"][nn]
            if not (e.get("carried_on") and t.get("fix")):  # a fix carried on keeps what it was started for
                t["first"] = {"checks": t.get("checks", []), "reply_file": t.get("reply_file")}
                t["fix"] = {"t": e["t"], "failed": e.get("failed", []), "details": e.get("details", {}),
                            "stages": [{"stage": FIX_STAGES[0], "t": e["t"]}]}
                t.pop("session_id", None)
                t.pop("reply_file", None)
            t.update(state="FIXING", checks=[], rechecking=False)
        elif kind == "fix stage" and run["tickets"].get(nn, {}).get("fix") and e.get("stage") in FIX_STAGES:
            stages = run["tickets"][nn]["fix"]["stages"]
            if FIX_STAGES.index(e["stage"]) > FIX_STAGES.index(stages[-1]["stage"]):  # never back
                stages.append({"stage": e["stage"], "t": e["t"]})
        elif kind == "ticket rechecked":
            run["tickets"][nn].update(state="RUNNING", checks=[], rechecking=True)
        elif kind == "recheck finished":
            failed = e.get("failed", [])
            run["tickets"][nn].setdefault("tries", []).append(
                {"t": e["t"], "kind": "Re-check", "state": "failed" if failed else "passed", "failed": failed})
        elif kind in ("run carried on", "run adopted"):
            run["stopped"] = run["stopping"] = None
        elif kind in ("tick", "build tick"):  # "build tick": runs recorded before the Review and Clicks ticks
            t, which = run["tickets"].get(nn), e.get("tick", "build")
            if t and t["state"] in ("WAITING", "LEFT OUT"):
                if which == "build":
                    t["state"] = "WAITING" if e.get("on") else "LEFT OUT"
                elif which in ("review", "clicks"):
                    t[which] = bool(e.get("on"))
        elif kind == "own pick":  # a waiting ticket's own model or effort (None: the default again)
            t = run["tickets"].get(nn)
            if t and t["state"] in ("WAITING", "LEFT OUT") and e.get("pick") in ("model", "effort"):
                own = t.setdefault("own", {})
                if e.get("value") is None:
                    own.pop(e["pick"], None)
                else:
                    own[e["pick"]] = e["value"]
        elif kind in ("ticket skipped", "ticket blocked"):
            run["tickets"].setdefault(nn, {}).update(
                state="SKIPPED" if kind == "ticket skipped" else "STOPPED",
                title=e.get("title"), failed=[e.get("why", "")], finished=e["t"])
        elif kind == "session started" and nn in run["tickets"]:
            t = run["tickets"][nn]
            t["sessions"] = t.get("sessions", 0) + 1
        elif kind == "stage" and nn in run["tickets"] and e.get("stage") in STAGES:
            stages = run["tickets"][nn].setdefault("stages", [])
            if not stages or STAGES.index(e["stage"]) > STAGES.index(stages[-1]["stage"]):  # never back
                stages.append({"stage": e["stage"], "t": e["t"]})
        elif kind == "session ended":
            t = run["tickets"][nn]
            t.update(reply_file=e.get("reply_file"), exit=e.get("exit"))
            if e.get("session_id"):
                t["session_id"] = e["session_id"]
        elif kind in WAITS:  # waiting for the reset, a new login or the network, its session kept
            run["tickets"][nn].update(state="LIMIT", limit={
                "what": WAITS[kind], "account": e.get("account"), "resets": e.get("resets"),
                "until": e.get("until"), "text": e.get("text"), "since": e["t"]})
        elif kind in WAITS_OVER:  # the time the wait cost
            run["tickets"][nn].setdefault("waits", []).append({"what": WAITS_OVER[kind], "seconds": e.get("seconds")})
        elif kind == "session carried on":
            t = run["tickets"][nn]  # a fix session carried on is still FIXING
            t.update(state="FIXING" if e.get("fix") or t.get("fix") else "RUNNING", limit=None,
                     carry_ons=e.get("carry_on"))
        elif kind == "check":
            run["tickets"][nn].setdefault("checks", []).append(
                {"name": e["check"], "passed": e["passed"], "detail": e.get("detail", "")})
        elif kind == "ticket finished":
            t = run["tickets"][nn]
            t.update(state=e["state"], failed=e.get("failed", []), seconds=e.get("seconds"), finished=e["t"])
            if not t.get("rechecking"):  # a re-check's result is already its try
                t.setdefault("tries", []).append(_try(t, e, e["state"], e.get("failed", [])))
            t["rechecking"] = False
        elif kind == "run stopped":
            run["stopped"] = {"t": e["t"], "why": e.get("why", "")}
            run["stopping"] = None
        elif kind == "run finished":
            run["finished"] = e["t"]
        elif kind == "notice":
            run["notices"].append({"t": e["t"], "what": e.get("what"), "ok": bool(e.get("ok"))})
        elif kind == "note":
            run["notes"] += 1
            run["last_note"] = {"t": e["t"], "ticket": nn}
    return run


def _try(t, e, state, failed):
    """One try of a ticket: its ticket session or its fix session, as it ended, with its reply's file."""
    return {"t": e["t"], "kind": "Fix session" if t.get("fix") else "Ticket session", "state": state,
            "failed": failed, "reply_file": t.get("reply_file")}


# A run stops at one ticket: the one running or fixing (the program died), stopped, or failed.
STOPPED_AT = ("RUNNING", "FIXING", "STOPPED", "FAILED", "CHROME")


def carry_plan(events):
    """What Carry on does with a run that did not finish, read from its events; None if it finished.

    `ticket` is where it stopped (None: between tickets); `recheck` whether that ticket's session started
    (then `started` is its last "ticket started" event: the head, Status and uncommitted files before
    it, its ticks); `rest` the tickets still to come, in order, `left_out` those of them ticked off."""
    run = fold(events)
    if run["finished"] or not run["started"]:
        return None
    starts, baseline, session = {}, None, None
    for e in events:
        if e.get("event") == "ticket started":
            starts[e.get("ticket")] = e
        elif e.get("event") == "session started":
            session = e
        elif e.get("event") == "session ended":
            session = None
        elif e.get("event") == "baseline":
            baseline = e.get("failing", [])
    ts, order = run["tickets"], run["order"]
    at = next((n for n in order if ts[n]["state"] in STOPPED_AT), None)
    after = order[order.index(at) + 1:] if at else order
    rest = [n for n in after if ts[n]["state"] in ("WAITING", "LEFT OUT")]
    t = ts.get(at, {})
    if at and at not in starts:  # blocked before its session: judged again at its turn
        rest.insert(0, at)
    why = (t.get("failed") or [""])[0] if t.get("state") in ("STOPPED", "CHROME") else ""
    return {
        "ticket": at, "state": t.get("state"), "recheck": at in starts, "started": starts.get(at),
        "session_id": t.get("session_id"), "seconds": t.get("seconds") or 0, "failed": t.get("failed", []),
        # The "session started" event of a session with no end recorded: a program that died may have
        # left it running (its pid, its process's creation time, where its stream starts).
        "session": session,
        # Its fix session, once one started: what it was started for ({"failed", "details"}), else None.
        "fix": {k: t["fix"][k] for k in ("failed", "details")} if t.get("fix") else None,
        "why": why or ("the program stopped" if t.get("state") in ("RUNNING", "FIXING")
                       else (run["stopped"] or {}).get("why", "")),
        "rest": rest, "left_out": [n for n in rest if ts[n]["state"] == "LEFT OUT"],
        "ticks": {n: {"review": ts[n].get("review", True), "clicks": ts[n].get("clicks", True)} for n in rest},
        "own": {n: dict(ts[n].get("own") or {}) for n in rest}, "model": run["model"],
        "skipped": [n for n in order if ts[n]["state"] == "SKIPPED"], "baseline": baseline,
    }


def running_ticket(run):
    """The folded run's ticket in its session now (its fix session, or waiting to carry it on), or None."""
    return next((nn for nn in run["order"]
                 if run["tickets"].get(nn, {}).get("state") in ("RUNNING", "FIXING", "LIMIT")), None)
