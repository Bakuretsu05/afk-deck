"""One run: the check's baseline, then per ticket a fresh `claude -p` session and the five checks."""
import ctypes
import os
import subprocess
import sys
import threading
import time

from deck import checks, record, stream, tickets

# Markers that make this PC's app control deny a `claude` started from inside another (exit 400, a popup).
CLEARED = ("AI_AGENT", "__PM_AI_MONITORED", "CLAUDECODE", "CLAUDE_PID")
CLEARED_PREFIX = "CLAUDE_CODE_"
SESSION_SETTINGS = os.path.join(record.ROOT, "session-settings.json")


def session_env():
    return {k: v for k, v in os.environ.items()
            if k.upper() not in CLEARED and not k.upper().startswith(CLEARED_PREFIX)}


def claude_exe():
    return os.path.join(os.environ["USERPROFILE"], ".local", "bin", "claude.exe")


def prompt(ws, ticket):
    return f"/implement {ws['tickets']}\\{ticket.file}\n\n{ws['rules']}"


def keep_awake(on):
    """Keeps Windows awake while a run lasts (this thread's request, released when it ends)."""
    if sys.platform == "win32":
        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0))


class Runner:
    def __init__(self, ws):
        self.ws = ws
        self.lock = threading.Lock()
        self.run = None  # the run this program is working on, None when idle

    @property
    def busy(self):
        return self.run is not None

    def start(self, numbers):
        with self.lock:
            if self.run:
                return None
            self.run = record.new_run()
        threading.Thread(target=self._run, args=(self.run, list(numbers)), daemon=True).start()
        return self.run

    def _run(self, run, numbers):
        keep_awake(True)
        try:
            record.event(run, "run started", workspace=self.ws["name"], tickets=numbers)
            text = checks.run_check(self.ws)
            record.write_text(run, "baseline-check.txt", text)
            base = checks.read(self.ws, text)
            record.event(run, "baseline", failing=base.failing, summary=base.summary)
            folder = os.path.join(self.ws["repo"], self.ws["tickets"])
            for nn in numbers:
                match = [t for t in tickets.list_tickets(folder) if t.number == nn]
                if not match:
                    record.event(run, "run stopped", why=f"ticket {nn} not found")
                    return
                self._ticket(run, match[0], base)
            record.event(run, "run finished")
        except Exception as e:  # the run stops, the program and the page stay up
            record.event(run, "run stopped", why=f"{type(e).__name__}: {e}")
        finally:
            keep_awake(False)
            self.run = None

    def _ticket(self, run, ticket, base):
        repo, nn = self.ws["repo"], ticket.number
        began = time.monotonic()
        old_head, dirty_before = checks.head(repo), checks.dirty(repo)
        record.event(run, "ticket started", ticket=nn, title=ticket.title, file=ticket.file,
                     status=ticket.status, head=old_head)

        exit_code, s = self._session(run, ticket)
        record.write_text(run, f"{nn}-reply.md", s.reply or "")
        record.event(run, "session ended", ticket=nn, exit=exit_code, session_id=s.session_id,
                     is_error=s.is_error, reply_file=f"{nn}-reply.md")

        results = []

        def check(name, passed, detail=""):
            results.append((name, passed))
            record.event(run, "check", ticket=nn, check=name, passed=passed, detail=detail)

        check(checks.CLEAN, exit_code == 0 and bool(s.reply) and not s.is_error,
              f"exit {exit_code}" + ("" if s.reply else ", no final reply") + (", error result" if s.is_error else ""))
        new_head = checks.head(repo)
        on_top = new_head != old_head and checks.git(repo, "merge-base", "--is-ancestor", old_head, new_head)[0] == 0
        check(checks.COMMIT, on_top, f"{old_head[:7]} to {new_head[:7]}")
        after = tickets.read_ticket(os.path.join(repo, self.ws["tickets"], ticket.file))
        check(checks.STATUS, after.status != ticket.status, after.status)
        left = checks.left_uncommitted(dirty_before, checks.dirty(repo))
        check(checks.UNCOMMITTED, not left, "; ".join(left))
        text = checks.run_check(self.ws)
        record.write_text(run, f"{nn}-check.txt", text)
        out = checks.read(self.ws, text)
        new = checks.new_failures(base.failing, out.failing)
        # No summary line means the check itself broke (a traceback has no failing rows either).
        check(checks.CHECK, not new and out.summary is not None,
              (f"new failing: {', '.join(new)}; " if new else "") + (out.summary or "no summary line"))

        failed = [name for name, passed in results if not passed]
        state = "FAILED" if failed else ("HELD" if after.status.startswith("held") else "BUILT")
        record.event(run, "ticket finished", ticket=nn, state=state, failed=failed,
                     seconds=round(time.monotonic() - began))

    def _session(self, run, ticket):
        nn = ticket.number
        empty = record.path(run, "empty-stdin.txt")
        record.write_text(run, "empty-stdin.txt", "")
        cmd = [claude_exe(), "-p", prompt(self.ws, ticket), "--permission-mode", "dontAsk",
               "--settings", SESSION_SETTINGS, "--chrome", "--output-format", "stream-json", "--verbose"]
        s = stream.Stream()
        out = record.retry(lambda: open(record.path(run, f"{nn}-session.jsonl"), "a", encoding="utf-8"))
        err = record.retry(lambda: open(record.path(run, f"{nn}-session.err"), "w", encoding="utf-8"))
        try:
            with open(empty, "rb") as stdin:
                p = subprocess.Popen(cmd, cwd=self.ws["repo"], env=session_env(), stdin=stdin,
                                     stdout=subprocess.PIPE, stderr=err or subprocess.DEVNULL,
                                     creationflags=checks.NO_WINDOW)
            record.event(run, "session started", ticket=nn, pid=p.pid)
            for raw in p.stdout:
                line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                if out:
                    out.write(line + "\n")
                    out.flush()
                stream.read_line(s, line)
            return p.wait(), s
        finally:
            for f in (out, err):
                if f:
                    f.close()
