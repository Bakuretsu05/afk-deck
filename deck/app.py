"""The page on 127.0.0.1:8766 and the calls it makes: the state (with the running ticket's stages and
latest tool line), Start, a waiting ticket's ticks, and a ticket's whole reply (Open in full)."""
import html
import os

from flask import Flask, abort, jsonify, request, send_from_directory

from deck import record, stream, tickets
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
            if badge in ("RUNNING", "LIMIT") and run["stopped"]:
                badge = "STOPPED"
            known = all_tickets.get(nn, tickets.Ticket(nn, ""))
            reply = record.read_text(run_id, t["reply_file"]) if t.get("reply_file") else None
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
        "run": {"id": run_id, "started": run["started"], "finished": run["finished"],
                "stopped": run["stopped"], "notices": run["notices"]} if run else None,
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

    return app
