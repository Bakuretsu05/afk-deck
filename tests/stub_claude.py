r"""A stand-in for `claude` on the sample workspace (out\sample-limit-settings.json): a made-up usage limit;
with `--offline` (out\sample-offline-settings.json), a made-up lost connection; with `--login`
(out\sample-login-settings.json), a made-up refused login (a 401); with `--build`
(out\sample-chrome-settings.json), no limit: it builds the ticket at once, skipping its clicks when the
prompt says how (taking the seconds out\stub-slow.txt names, if any). The end of a run's click pass and summary prompts write what they ask, and commit.

Started fresh (`-p`), it writes a stream that hits a usage limit in a middle `result` line, with a
`rate_limit_event` whose reset is two hours away, and exits 1; with `--offline`, an error result holding a
Cloudflare 403 page, and exits 1. Carried on (`--resume <id> -p ...`), it
builds the ticket its prompt names (a file, the Status set to built, one commit) and replies. Every call's
arguments go to out\stub-claude-calls.jsonl.
"""
import datetime
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SESSION = "stub-session-1"


def say(obj):
    print(json.dumps(obj), flush=True)


def main(argv):
    sys.stdout.reconfigure(encoding="utf-8")  # as the real `claude` writes its stream
    with open(os.path.join(ROOT, "out", "stub-claude-calls.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.time(), "argv": argv}) + "\n")
    text = argv[argv.index("-p") + 1] if "-p" in argv else ""
    found = re.search(r"([\w.-]+\\)?(\d+-[\w-]+\.md)", text)
    given = {k: argv[argv.index(f"--{k}") + 1] for k in ("model", "effort") if f"--{k}" in argv}
    say({"type": "system", "subtype": "init", "session_id": SESSION, **given})  # as claude's: the model it runs on
    if text.startswith("Click pass"):  # each named ticket gets its click pass line
        for path in re.findall(r"`([\w.-]+\\\d+-[\w-]+\.md)`", text):
            with open(path, "a", encoding="utf-8", newline="\n") as f:
                f.write("\n- Click pass: clicked the page (stub)\n")
            subprocess.run(["git", "add", path], check=True, capture_output=True)
        subprocess.run(["git", "commit", "-q", "-m", "Click pass"], check=True, capture_output=True)
        say({"type": "result", "subtype": "success", "is_error": False, "session_id": SESSION,
             "result": "Click pass done."})
        return 0
    if text.startswith("Summary session"):  # Marvin's summary and the field notes entry, committed
        summary, notes = re.findall(r"`([A-Za-z]:\\[^`]+\.md)`", text)[:2]
        facts = text.split("The run's facts:\n", 1)[-1]
        with open(summary, "w", encoding="utf-8") as f:
            f.write("1 built (stub summary)\n\n" + facts + "\n")
        os.makedirs(os.path.dirname(notes), exist_ok=True)
        with open(notes, "w", encoding="utf-8") as f:
            f.write("# Field notes (stub)\n\n" + facts + "\n")
        subprocess.run(["git", "add", notes], check=True, capture_output=True)
        subprocess.run(["git", "commit", "-q", "-m", "Field notes (stub)"], check=True, capture_output=True)
        say({"type": "result", "subtype": "success", "is_error": False, "session_id": SESSION,
             "result": "Summary written."})
        return 0
    if "--offline" in argv and "--resume" not in argv:  # the connection lost: a Cloudflare 403 page
        say({"type": "assistant", "message": {"content": [{"type": "text", "text": "Reading the ticket"}]},
             "session_id": SESSION})
        say({"type": "result", "subtype": "success", "is_error": True, "api_error_status": 403,
             "result": "API Error: 403 <title>Attention Required! | Cloudflare</title>", "session_id": SESSION})
        return 1
    if "--login" in argv and "--resume" not in argv:  # the login refused: a 401
        say({"type": "result", "subtype": "success", "is_error": True, "api_error_status": 401,
             "result": "API Error: 401 authentication_error · Please run /login", "session_id": SESSION})
        return 1
    if "--resume" not in argv and "--build" not in argv:
        resets = int(time.time()) + 2 * 3600
        say({"type": "assistant", "message": {"content": [{"type": "text", "text": "Reading the ticket"}]},
             "session_id": SESSION})
        say({"type": "rate_limit_event", "session_id": SESSION, "rate_limit_info": {
            "status": "rejected", "resetsAt": resets, "rateLimitType": "five_hour", "unifiedWindows": {
                "five_hour": {"utilization": 1, "resetsAt": resets},
                "seven_day": {"utilization": 0.4, "resetsAt": resets + 3 * 86400}}}})
        say({"type": "result", "subtype": "success", "is_error": True, "api_error_status": 429,
             "result": "You've hit your session limit \u00b7 resets 9:00am", "session_id": SESSION})
        say({"type": "result", "subtype": "error_during_execution", "is_error": True,
             "result": "Execution stopped", "session_id": SESSION})
        return 1
    if not found:
        say({"type": "result", "is_error": True, "result": "no ticket named in the prompt", "session_id": SESSION})
        return 1
    try:  # out\stub-slow.txt: seconds a build takes, so a click can catch a ticket running
        time.sleep(float(open(os.path.join(ROOT, "out", "stub-slow.txt"), encoding="utf-8").read()))
    except (OSError, ValueError):
        pass
    folder, file = (found.group(1) or "").rstrip("\\") or "tickets", found.group(2)
    nn = file.split("-")[0]
    path = os.path.join(folder, file)
    with open(path, encoding="utf-8") as f:
        body = f.read()
    today = datetime.date.today().isoformat()
    body = re.sub(r"^\*\*Status:\*\*.*$", f"**Status:** built ({today})", body, count=1, flags=re.M)
    if "--build" in argv and "Clicks skipped:" in text:  # no browser in a stub: the click pass does them
        body = body.rstrip("\n") + "\n\n- Clicks skipped: no browser answered (stub)\n"
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(body)
    with open(f"stub-{nn}.txt", "w", encoding="utf-8") as f:
        f.write("carried on after a limit\n")
    subprocess.run(["git", "add", path, f"stub-{nn}.txt"], check=True, capture_output=True)
    subprocess.run(["git", "commit", "-q", "-m", f"Ticket {nn}: carried on after a limit"], check=True,
                   capture_output=True)
    say({"type": "result", "subtype": "success", "is_error": False, "session_id": SESSION,
         "result": f"Built {nn} after carrying on from a usage limit."})
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
