"""The page on 127.0.0.1:8766 and the calls it makes: the state, Start, and a waiting ticket's Build tick."""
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
                        "badge": badge, "started": t.get("started"), "seconds": t.get("seconds"),
                        "failed": t.get("failed", []), "checks": t.get("checks", []), "reply": reply,
                        "in_run": True, "ready": False}
    for t in all_tickets.values():
        if t.number in rows:  # in the last run: keeps its badge, and can be ticked again while still ready
            rows[t.number]["ready"] = t.ready
        elif t.ready:
            rows[t.number] = {"number": t.number, "title": t.title, "badge": "READY",
                              "blocked_by": t.blocked_by, "in_run": False, "ready": True}
    return {
        "workspace": ws["name"],
        "running": runner.busy,
        "run": {"id": run_id, "started": run["started"], "finished": run["finished"],
                "stopped": run["stopped"]} if run else None,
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
        numbers = (request.get_json(silent=True) or {}).get("tickets") or []
        ready = {t.number for t in tickets.list_tickets(os.path.join(ws["repo"], ws["tickets"])) if t.ready}
        if not numbers or not set(numbers) <= ready:
            return jsonify(error="tick ready tickets only"), 400
        run = runner.start(numbers)
        if not run:
            return jsonify(error="a run is going"), 409
        return jsonify(run=run), 202

    @app.post("/api/build")
    def api_build():
        body = request.get_json(silent=True) or {}
        if not runner.set_build(str(body.get("ticket")), bool(body.get("on"))):
            return jsonify(error="only a waiting ticket's tick can change"), 409
        return jsonify(ok=True)

    return app
