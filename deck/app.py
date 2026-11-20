"""The page on 127.0.0.1:8766 and the calls it makes: the state, Start, Stop, Carry on, and a waiting
ticket's ticks."""
import os

from flask import Flask, jsonify, request, send_from_directory

from deck import record, tickets
from deck.runner import Runner

HERE = os.path.dirname(os.path.abspath(__file__))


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
            if badge in ("RUNNING", "FIXING") and run["stopped"]:
                badge = "STOPPED"
            known = all_tickets.get(nn, tickets.Ticket(nn, ""))
            reply = text(t.get("reply_file"))
            tries = [dict(x, reply=text(x.get("reply_file"))) for x in t.get("tries", [])]
            fix = t.get("fix") and dict(t["fix"], first_checks=t["first"]["checks"],
                                        first_reply=text(t["first"]["reply_file"]))
            rows[nn] = {"number": nn, "title": t.get("title") or known.title, "blocked_by": known.blocked_by,
                        "badge": badge, "review": t.get("review", True), "clicks": t.get("clicks", True),
                        "started": t.get("started"), "seconds": t.get("seconds"),
                        "failed": t.get("failed", []), "checks": t.get("checks", []), "reply": reply,
                        "tries": tries, "fix": fix, "session_id": t.get("session_id"),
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
                "stopped": run["stopped"], "stopping": run["stopping"], "carry": carry} if run else None,
        "tickets": sorted(rows.values(), key=lambda r: int(r["number"])),
    }


def make_app(ws):
    app = Flask(__name__)
    runner = Runner(ws)
    runner.recover()  # after a crash or a restart: adopts a session still running, or shows the run stopped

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

    return app
