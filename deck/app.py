"""The page on 127.0.0.1:8766 and the calls it makes: the state, Start, a waiting ticket's ticks, a note."""
import os

from flask import Flask, jsonify, request, send_from_directory

from deck import record, tickets
from deck.runner import Runner

HERE = os.path.dirname(os.path.abspath(__file__))


def state(ws, runner):
    folder = os.path.join(ws["repo"], ws["tickets"])
    all_tickets = {t.number: t for t in tickets.list_tickets(folder)}
    run_id = runner.run or record.latest_run()
    run = record.fold(record.read_events(run_id)) if run_id else None
    rows = {}
    if run:
        if not run["finished"] and not run["stopped"] and runner.run != run_id:
            run["stopped"] = {"t": None, "why": "the program stopped"}
        for nn in run["order"]:
            t = run["tickets"][nn]
            badge = t["state"]
            if badge == "RUNNING" and run["stopped"]:
                badge = "STOPPED"
            known = all_tickets.get(nn, tickets.Ticket(nn, ""))
            reply = record.read_text(run_id, t["reply_file"]) if t.get("reply_file") else None
            rows[nn] = {"number": nn, "title": t.get("title") or known.title, "blocked_by": known.blocked_by,
                        "badge": badge, "review": t.get("review", True), "clicks": t.get("clicks", True),
                        "started": t.get("started"), "seconds": t.get("seconds"),
                        "failed": t.get("failed", []), "checks": t.get("checks", []), "reply": reply,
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
        "run": {"id": run_id, "started": run["started"], "finished": run["finished"],
                "stopped": run["stopped"], "notes": run["notes"], "last_note": run["last_note"]} if run else None,
        "tickets": sorted(rows.values(), key=lambda r: int(r["number"])),
    }


def make_app(ws):
    app = Flask(__name__)
    runner = Runner(ws)

    @app.get("/")
    def page():
        return send_from_directory(HERE, "page.html")

    @app.get("/api/state")
    def api_state():
        return jsonify(state(ws, runner))

    @app.post("/api/start")
    def api_start():
        body = request.get_json(silent=True) or {}
        numbers = body.get("tickets") or []
        ready = {t.number for t in tickets.list_tickets(os.path.join(ws["repo"], ws["tickets"])) if t.ready}
        review_off, clicks_off = body.get("review_off") or [], body.get("clicks_off") or []
        lists = (numbers, review_off, clicks_off)
        if (not numbers or not all(isinstance(x, list) and all(isinstance(n, str) for n in x) for x in lists)
                or not set(numbers) <= ready):
            return jsonify(error="tick ready tickets only"), 400
        run = runner.start(numbers, review_off=set(review_off), clicks_off=set(clicks_off))
        if not run:
            return jsonify(error="a run is going"), 409
        return jsonify(run=run), 202

    @app.post("/api/tick")
    def api_tick():
        """A waiting ticket's Build, Review or Clicks tick during a run."""
        body = request.get_json(silent=True) or {}
        if not runner.set_tick(str(body.get("ticket")), str(body.get("tick")), bool(body.get("on"))):
            return jsonify(error="only a waiting ticket's tick can change"), 409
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
