"""The Chrome check: a short `claude -p` session lists the connected browsers; one of the settings'
`browsers` (this PC's Chrome profiles) listed means the run can click. Another machine's browser is
shown, never used."""
import json
import re
import subprocess

from deck import checks

PROMPT = ("Load mcp__claude-in-chrome__list_connected_browsers with ToolSearch, call it, and reply with its "
          "raw result only.")
TOOLS = "ToolSearch,mcp__claude-in-chrome__list_connected_browsers"
WAIT = 180  # seconds before a check that never answers counts as no Chrome
DEVICE = re.compile(r'"deviceId"\s*:\s*"([^"]+)"')
NAME = re.compile(r'"name"\s*:\s*"([^"]*)"')


def command(exe):
    return [exe, "-p", PROMPT, "--chrome", "--model", "haiku", "--permission-mode", "dontAsk",
            "--allowedTools", TOOLS, "--output-format", "json"]


def read_reply(text, browsers):
    """The check's answer from its `--output-format json` output: {"ok", "listed": [{"id", "name",
    "ours"}], "error"}. `ok` when one of `browsers` is listed."""
    try:
        out = json.loads(text)
        result = str(out.get("result") or "") if isinstance(out, dict) else ""
        error = str(out.get("result") or "check failed")[:200] if isinstance(out, dict) and out.get("is_error") else None
    except ValueError:
        result, error = "", ((text or "").strip()[:200] or "no answer")
    listed = []
    for part in re.split(r"(?=\"deviceId\")", result)[1:]:  # each browser's own fields, in the order listed
        m = DEVICE.match(part)
        if m and m.group(1) not in [b["id"] for b in listed]:
            name = NAME.search(part)
            listed.append({"id": m.group(1), "name": name.group(1) if name else "",
                           "ours": m.group(1) in browsers})
    return {"ok": any(b["ours"] for b in listed), "listed": listed,
            "error": error if not listed else None}


def check(ws, exe, env, empty):
    """Runs the check (the settings' `chrome_check` stand-in, if any, given the check's own arguments) with
    stdin from the empty file `empty`; its answer as read_reply's."""
    cmd = [*ws["chrome_check"], *command(exe)[1:]] if ws.get("chrome_check") else command(exe)
    try:
        with open(empty, "rb") as stdin:
            p = subprocess.run(cmd, cwd=ws["repo"], env=env, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", stdin=stdin, timeout=WAIT, creationflags=checks.NO_WINDOW)
        return read_reply(p.stdout, ws.get("browsers", []))
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"ok": False, "listed": [], "error": f"{type(e).__name__}: {e}"[:200]}


def missing_text(account):
    return (f"Paused: no Chrome for {account or 'this account'}. Open its Chrome window with the Claude "
            "extension connected, then Carry on")


def wanted(ws):
    """Whether this workspace clicks at all: it names its PC's browsers."""
    return bool(ws.get("browsers"))

