"""The end of a run: the tickets whose clicks were skipped (for the click pass), the run's facts for the
summary session (every stop, pause, wait, Chrome gap, fix and note, with the time each cost), and the
two sessions' prompts."""
import datetime
import os
import re

from deck import record

SKIPPED = re.compile(r"^\W*clicks skipped\b", re.IGNORECASE | re.MULTILINE)
PASSED = re.compile(r"^\W*click pass\b", re.IGNORECASE | re.MULTILINE)
CLICKS_SKIP = ("If no browser answers when you need one, skip the clicks, write `Clicks skipped: <reason>` "
               "under the ticket's Comments, and go on: the run's click pass does them")
BUILT = ("BUILT", "BUILT, NO REVIEW", "FIXED", "HELD")


def skipped_clicks(ws, run):
    """The run's built tickets with Clicks on whose Comments say their clicks were skipped and no click
    pass has answered yet: [(number, file)] in run order."""
    out = []
    for nn in run["order"]:
        t = run["tickets"].get(nn, {})
        if t.get("state") not in BUILT or not t.get("clicks", True) or not t.get("file"):
            continue
        try:
            with open(os.path.join(ws["repo"], ws["tickets"], t["file"]), encoding="utf-8") as f:
                text = f.read()
        except OSError:
            continue
        if SKIPPED.search(text) and not PASSED.search(text):
            out.append((nn, t["file"]))
    return out


def click_pass_prompt(ws, items):
    names = "\n".join(f"- `{ws['tickets']}\\{f}` ({nn})" for nn, f in items)
    return ("Click pass for this run: each ticket below skipped its clicks (its Comments say `Clicks skipped` "
            "and why). In one pass, do every skipped click in Chrome, then write under each ticket's Comments "
            "`Click pass: <what you clicked and what you saw>`, and commit (one commit, subject `Click pass`). "
            "Change no code.\n\n" + names + "\n\n" + ws["rules"])


def _clock(t):
    try:
        return datetime.datetime.fromisoformat(t).strftime("%H:%M")
    except (TypeError, ValueError):
        return "?"


def _cost(seconds):
    if seconds is None:
        return "time not kept"
    seconds = int(seconds)
    return f"{seconds // 3600} h {seconds % 3600 // 60} min" if seconds >= 3600 else (
        f"{seconds // 60} min {seconds % 60} s" if seconds >= 60 else f"{seconds} s")


def _since(a, b):
    try:
        return (datetime.datetime.fromisoformat(b) - datetime.datetime.fromisoformat(a)).total_seconds()
    except (TypeError, ValueError):
        return None


def digest(events):
    """The run's facts, one line each, with its time and what it cost; accounts named A, B, ... in the order
    they appear, never by email; no ticket titles."""
    names = {}

    def who(email):
        if not email:
            return "an account"
        if email not in names:
            names[email] = "account " + chr(ord("A") + len(names) % 26)
        return names[email]

    lines, fix_at, chrome_gap = [], {}, None
    for e in events:
        kind, nn, t = e.get("event"), e.get("ticket"), e.get("t")
        at = f"{_clock(t)}"
        if kind == "account":
            who(e.get("account"))
        elif kind == "limit over":
            lines.append(f"{at} limit wait on {nn}, over because {e.get('why')}, cost {_cost(e.get('seconds'))}")
        elif kind == "limit":
            who(e.get("account"))
        elif kind == "login over":
            lines.append(f"{at} login refused on {nn}, wait over because {e.get('why')}, cost {_cost(e.get('seconds'))}")
        elif kind == "no connection over":
            lines.append(f"{at} no connection on {nn}, cost {_cost(e.get('seconds'))}")
        elif kind == "chrome missing":
            chrome_gap = chrome_gap or t
            lines.append(f"{at} pause: no Chrome for {who(e.get('account'))} before or during {nn}")
        elif kind == "chrome check" and e.get("ok") and chrome_gap:
            lines.append(f"{at} Chrome back, the gap cost {_cost(_since(chrome_gap, t))}")
            chrome_gap = None
        elif kind == "ticket stopped":
            lines.append(f"{at} stop: {nn}, {e.get('why')}")
        elif kind == "run stopped":
            lines.append(f"{at} run stopped: {e.get('why')}")
        elif kind == "run carried on":
            lines.append(f"{at} Carry on from {e.get('ticket') or 'between tickets'}")
        elif kind == "run adopted":
            lines.append(f"{at} the program restarted and adopted {e.get('ticket')}'s session")
        elif kind == "fix started" and not e.get("carried_on"):
            fix_at[nn] = t
            lines.append(f"{at} fix session for {nn}: {', '.join(e.get('failed', []))} failed")
        elif kind == "ticket finished" and nn in fix_at:
            worked = e.get("state") != "FAILED"
            lines.append(f"{at} fix for {nn} {'worked' if worked else 'did not work'} ({e.get('state')}), "
                         f"cost {_cost(_since(fix_at.pop(nn), t))}")
        elif kind == "ticket finished" and e.get("state") in ("FAILED", "STOPPED"):
            lines.append(f"{at} {nn} {e.get('state')}: {', '.join(e.get('failed', []))}")
        elif kind == "ran too long":
            lines.append(f"{at} {nn} ran too long")
        elif kind == "notice" and not e.get("ok"):
            lines.append(f"{at} Windows notice failed ({e.get('what')})")
        elif kind == "note":
            lines.append(f"{at} Marvin's note{f' on {nn}' if nn else ''}: {e.get('text', '')}")
    for email, name in names.items():  # a note may name an account: never its email
        lines = [line.replace(email, name) for line in lines]
    return lines


def notes_file(run_id):
    """`2026-11-23_1124` -> `2026-11-23-run-1124.md`."""
    day, _, hm = run_id.partition("_")
    return f"{day}-run-{hm}.md"


def summary_prompt(ws, run_id, facts, summary_path, notes_path):
    return "\n\n".join([
        "Summary session for an AFK Deck run that has ended. Write two files from the run record "
        f"(`{record.path(run_id, record.EVENTS)}`, each session's reply and check output beside it) and the "
        "tickets' Comments.",
        f"1. `{summary_path}`, for Marvin: per ticket, what was built, fixed, not reviewed, decided without him "
        "(from its Comments), before and after, clicks skipped then done, defects filed as `needs-triage`, and "
        "what he should click. Start with one line of counts.",
        f"2. `{notes_path}`, the run's field notes entry, as `field-notes\\README.md` gives it: one line per "
        "thing that happened (each fact below), when, the time it cost, and **a product would need:**. No "
        "ticket titles, account emails, project or customer names: write the shape.",
        "Commit the field notes entry only (`git add` it by path, subject `Field notes: run "
        f"{run_id}`). Change nothing else.",
        "The run's facts:\n" + ("\n".join(f"- {line}" for line in facts) or "- nothing interrupted the run"),
    ])

