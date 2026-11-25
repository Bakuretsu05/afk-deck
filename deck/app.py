"""The page on 127.0.0.1:8766 and the calls it makes: the state (with the running ticket's stages and
latest tool line), Start, Stop, Carry on, a waiting ticket's ticks, a ticket's whole reply (Open in full),
a note, and the `/afk-deck` window's look."""
import html
import json
import os

from flask import Flask, abort, jsonify, request, send_from_directory

from deck import record, runner as runner_mod, stream, tickets
from deck.window import Window
from deck.runner import Runner

HERE = os.path.dirname(os.path.abspath(__file__))
REPLY_PREVIEW = 1200  # characters of a reply the page's panel shows; Open in full shows the rest


def reply_page(run_id, nn):
    """A ticket's whole reply as its own page, or None when that run or reply is not in the record."""
    if run_id not in (os.listdir(record.RUNS) if os.path.isdir(record.RUNS) else []):
        return None
    t = record.fold(record.read_events(run_id))["tickets"].get(nn)
    text = record.read_text(run_id, t["reply_file"]) if t and t.get("reply_file") else None
    if text is None:
        return None
    title = html.escape(f"{nn} {t.get('title') or ''}".strip())
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{title}: reply</title>
<style>body{{margin:0;padding:24px;background:#0E1014;color:#E7E9EE;font:14px/1.5 Inter,system-ui,sans-serif}}
h1{{font:600 18px "Space Grotesk",sans-serif;margin:0 0 16px}}
pre{{white-space:pre-wrap;background:#1C212A;border-radius:8px;padding:16px;margin:0;color:#C9D1DD;font-size:13px}}
@media (prefers-color-scheme: light){{body{{background:#F4F6F9;color:#12151B}}pre{{background:#EEF1F5;color:#2C3340}}}}</style>
</head><body><h1>{title}</h1><pre id="reply">{html.escape(text)}</pre></body></html>"""


SUMMARY_PREVIEW = 1500  # characters of Marvin's summary the Finished panel shows


def summary_page(run_id):
    """Marvin's whole summary of a run as its own page, or None when the run has none."""
    if run_id not in (os.listdir(record.RUNS) if os.path.isdir(record.RUNS) else []):
        return None
    text = record.read_text(run_id, "summary.md")
    if text is None:
        return None
    title = html.escape(f"Run {run_id}: summary")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{title}</title>
<style>body{{margin:0;padding:24px;background:#0E1014;color:#E7E9EE;font:14px/1.5 Inter,system-ui,sans-serif}}
h1{{font:600 18px "Space Grotesk",sans-serif;margin:0 0 16px}}
pre{{white-space:pre-wrap;background:#1C212A;border-radius:8px;padding:16px;margin:0;color:#C9D1DD;font-size:13px}}
@media (prefers-color-scheme: light){{body{{background:#F4F6F9;color:#12151B}}pre{{background:#EEF1F5;color:#2C3340}}}}</style>
</head><body><h1>{title}</h1><pre id="summary">{html.escape(text)}</pre></body></html>"""


def save_default(settings, ws, model):
    """Writes the default model and effort to the settings entry of `ws` (the file `settings`) and to `ws`,
    so the next run starts from it."""
    with open(settings, encoding="utf-8") as f:
        data = json.load(f)
    entry = next(w for w in data["workspaces"] if w.get("name") == ws["name"])
    entry["model"] = dict(model)
    tmp = settings + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    os.replace(tmp, settings)
    ws["model"] = dict(model)


def own_badge(own):
    """A ticket's own model and effort as its badge (`Sonnet 5.5 · high`), "Default" for one not picked;
    None when it has neither."""
    if not own:
        return None
    return " · ".join([runner_mod.MODELS.get(own.get("model"), "Default"), own.get("effort") or "Default"])


def state(ws, runner):
    folder = os.path.join(ws["repo"], ws["tickets"])
    all_tickets = {t.number: t for t in tickets.list_tickets(folder)}
    run_id = runner.run or record.latest_run()
    events = record.read_events(run_id) if run_id else []
    run = record.fold(events) if run_id else None
    rows = {}
    carry = None

    def text(name):  # a file of the run's record, or None
        return record.read_text(run_id, name) if name else None
    if run and not run["finished"] and not runner.busy:
        plan = record.carry_plan(events)
        if plan:  # what Carry on will do, and what is left
            carry = {k: plan[k] for k in ("ticket", "state", "recheck", "session_id", "why")}
            carry["fix_started"] = plan["fix"] is not None  # its one fix session has started
            carry["next"] = plan["ticket"] or next((n for n in plan["rest"] if n not in plan["left_out"]), None)
            carry["left"] = ([plan["ticket"]] if plan["recheck"] else []) + [
                n for n in plan["rest"] if n not in plan["left_out"]]
    if run:
        if not run["finished"] and not run["stopped"] and runner.run != run_id:  # a crash or a restart
            run["stopped"] = {"t": record.last_time(events), "why": "the program stopped", "program": True}
        for nn in run["order"]:
            t = run["tickets"][nn]
            badge = t["state"]
            if badge in ("RUNNING", "LIMIT", "FIXING") and run["stopped"]:
                badge = "STOPPED"
            known = all_tickets.get(nn, tickets.Ticket(nn, ""))
            reply = text(t.get("reply_file"))
            tries = [dict(x, reply=text(x.get("reply_file"))) for x in t.get("tries", [])]
            fix = t.get("fix") and dict(t["fix"], first_checks=t["first"]["checks"],
                                        first_reply=text(t["first"]["reply_file"]))
            live = runner.live if runner.run == run_id else None
            rows[nn] = {"number": nn, "title": t.get("title") or known.title, "blocked_by": known.blocked_by,
                        "badge": badge, "review": t.get("review", True), "clicks": t.get("clicks", True),
                        "started": t.get("started"), "seconds": t.get("seconds"),
                        "failed": t.get("failed", []), "checks": t.get("checks", []),
                        "reply": reply[:REPLY_PREVIEW] if reply else reply,
                        "reply_cut": bool(reply) and len(reply) > REPLY_PREVIEW,
                        "stages": t.get("stages", []), "sessions": t.get("sessions", 0),
                        "finished": t.get("finished"),
                        "tool": live["tool"] if live and live["ticket"] == nn else None,
                        "limit": t.get("limit") if badge == "LIMIT" else None, "waits": t.get("waits", []),
                        "tries": tries, "fix": fix, "session_id": t.get("session_id"),
                        "own": t.get("own") or {}, "own_badge": own_badge(t.get("own")),
                        "model": t.get("model"), "effort": t.get("effort"),
                        "in_run": True, "ready": False}
    for t in all_tickets.values():
        if t.number in rows:  # in the last run: keeps its badge, and can be ticked again while still ready
            rows[t.number]["ready"] = t.ready
        elif t.ready:
            rows[t.number] = {"number": t.number, "title": t.title, "badge": "READY",
                              "blocked_by": t.blocked_by, "in_run": False, "ready": True}
    check = ws.get("check", {}).get("command", [])
    return {
        "workspace": ws["name"],
        "rules": ws.get("rules", ""),
        "check": " ".join(os.path.basename(c) if i == 0 else c for i, c in enumerate(check)),
        "running": runner.busy,
        "stages": list(stream.STAGES),
        "account": runner.login.current(),
        "usage": runner.usage,
        "browsers": ws.get("browsers", []),
        "run": {"id": run_id, "started": run["started"], "finished": run["finished"],
                "stopped": run["stopped"], "stopping": run["stopping"], "notices": run["notices"],
                "carry": carry, "notes": run["notes"], "last_note": run["last_note"],
                "chrome": run["chrome"], "ending": run["ending"], "click_pass": run["click_pass"],
                "summary": run["summary"] and dict(run["summary"], preview=(text("summary.md") or "")[:SUMMARY_PREVIEW]),
                "model": run["model"]}
        if run else None,
        "tickets": sorted(rows.values(), key=lambda r: int(r["number"])),
        "model": runner_mod.default_model(ws),  # the settings entry's default: the next run starts from it
        "models": [[k, v] for k, v in runner_mod.MODELS.items()],
        "efforts": list(runner_mod.EFFORTS),
    }


def make_app(ws, settings=None):
    """The page's app for the settings entry `ws`, read from the file `settings` (where the default model
    and effort are written; none: they are kept in `ws` only)."""
    app = Flask(__name__)
    runner = Runner(ws)
    runner.recover()  # after a crash or a restart: adopts a session still running, or shows the run stopped
    window = Window()

    def full_state():
        s = state(ws, runner)
        s["phone"] = window.status(s)
        return s

    @app.get("/")
    def page():
        return send_from_directory(HERE, "page.html")

    @app.get("/api/state")
    def api_state():
        return jsonify(full_state())

    @app.post("/api/window")
    def api_window():
        """A look from the `/afk-deck` window: it is there now. Answers the phone news it has not had."""
        run_id = runner.run or record.latest_run()
        news = window.look(record.read_events(run_id) if run_id else [])
        return jsonify(news=news, phone=window.status(state(ws, runner)))

    @app.get("/summary/<run_id>")
    def summary(run_id):
        """Open in full: Marvin's whole summary of a run."""
        page = summary_page(run_id)
        return page if page is not None else abort(404)

    @app.get("/reply/<run_id>/<nn>")
    def reply(run_id, nn):
        """Open in full: a ticket's whole reply."""
        page = reply_page(run_id, nn)
        return page if page is not None else abort(404)

    @app.post("/api/start")
    def api_start():
        body = request.get_json(silent=True) or {}
        numbers = body.get("tickets") or []
        ready = {t.number for t in tickets.list_tickets(os.path.join(ws["repo"], ws["tickets"])) if t.ready}
        review_off, clicks_off = body.get("review_off") or [], body.get("clicks_off") or []
        own = body.get("own") or {}
        lists = (numbers, review_off, clicks_off)
        if (not numbers or not all(isinstance(x, list) and all(isinstance(n, str) for n in x) for x in lists)
                or not set(numbers) <= ready):
            return jsonify(error="tick ready tickets only"), 400
        if not isinstance(own, dict) or not all(
                isinstance(o, dict) and all(runner_mod.valid_pick(k, v) for k, v in o.items()) for o in own.values()):
            return jsonify(error="pick a listed model and effort"), 400
        run = runner.start(numbers, review_off=set(review_off), clicks_off=set(clicks_off), own=own)
        if not run:
            return jsonify(error="a run is going"), 409
        return jsonify(run=run), 202

    @app.post("/api/stop")
    def api_stop():
        if not runner.stop():
            return jsonify(error="no run to stop"), 409
        return jsonify(ok=True), 202

    @app.post("/api/carry-on")
    def api_carry_on():
        run = runner.carry_on()
        if not run:
            return jsonify(error="nothing to carry on"), 409
        return jsonify(run=run), 202

    @app.post("/api/tick")
    def api_tick():
        """A waiting ticket's Build, Review or Clicks tick during a run."""
        body = request.get_json(silent=True) or {}
        if not runner.set_tick(str(body.get("ticket")), str(body.get("tick")), bool(body.get("on"))):
            return jsonify(error="only a waiting ticket's tick can change"), 409
        return jsonify(ok=True)

    @app.post("/api/model")
    def api_model():
        """The default model and effort, written to the settings entry: the next run starts from it."""
        body = request.get_json(silent=True) or {}
        model = {**runner_mod.default_model(ws), **{k: body[k] for k in runner_mod.PICKS if k in body}}
        if not all(runner_mod.valid_pick(k, model[k]) for k in runner_mod.PICKS):
            return jsonify(error="pick a listed model and effort"), 400
        if settings:
            save_default(settings, ws, model)
        else:
            ws["model"] = model
        return jsonify(model=model)

    @app.post("/api/own")
    def api_own():
        """A waiting ticket's own model or effort during a run (value null: back to the default)."""
        body = request.get_json(silent=True) or {}
        value = body.get("value")
        if not runner.set_own(str(body.get("ticket")), str(body.get("pick")), value if isinstance(value, str) else None):
            return jsonify(error="only a waiting ticket's model and effort can change"), 409
        return jsonify(ok=True)

    @app.post("/api/note")
    def api_note():
        """Marvin's note, saved to the run record with the time and the ticket running (or none)."""
        text = (request.get_json(silent=True) or {}).get("text")
        text = text.strip() if isinstance(text, str) else ""
        if not text:
            return jsonify(error="an empty note is not saved"), 400
        live = runner.run
        run_id = live or record.latest_run()
        if not run_id:
            return jsonify(error="no run yet"), 409
        nn = record.running_ticket(record.fold(record.read_events(run_id))) if run_id == live else None
        if not record.event(run_id, "note", ticket=nn, text=text):
            return jsonify(error="the run record could not be written"), 500
        run = record.fold(record.read_events(run_id))
        return jsonify(notes=run["notes"], last_note=run["last_note"])

    return app
