"""One run: the check's baseline, then per ticked ticket, in number order, a fresh `claude -p` session
and the five checks. A failed check, a blocker not built or a ticket that ran too long stops the run."""
import ctypes
import os
import subprocess
import sys
import threading
import time

from deck import account, checks, notice, record, stream, tickets

# Markers that make this PC's app control deny a `claude` started from inside another (exit 400, a popup).
CLEARED = ("AI_AGENT", "__PM_AI_MONITORED", "CLAUDECODE", "CLAUDE_PID")
CLEARED_PREFIX = "CLAUDE_CODE_"
SESSION_SETTINGS = os.path.join(record.ROOT, "session-settings.json")
TOO_LONG = 8 * 3600  # seconds on one ticket before its session tree is ended and the run stops
LOGIN_CHECK_SECONDS = 20  # between looks at the login while a run lasts
USAGE_EVERY = 300  # seconds: unchanged usage is still written this often, to keep its seen time
AFTER_RESET = 180  # seconds after a limit's reset before its session carries on
NO_RESET_WAIT = 1800  # seconds a limit waits when no rate_limit_event named its reset
CARRY_ONS = 30  # carry-ons on one ticket before the run stops (interrupted too often)
OFFLINE_RETRY = 600  # seconds between tries while the connection is lost
OFFLINE_GIVE_UP = 3 * 3600  # seconds without a connection before the run stops
LOGIN_WAIT_CHECK = 60  # seconds between looks at the login while a refused login waits
LOGIN_WAIT = 12 * 3600  # seconds a refused login waits for a new /login before the run stops
WHY = {"limit": "a usage limit", "login": "a refused login", "offline": "a lost connection"}


def limit_until(resets, now=None):
    """When a limit's wait ends (Unix seconds): 3 minutes after the reset, at least a minute from now; half
    an hour from now when the reset is unknown."""
    now = time.time() if now is None else now
    if not resets:
        return now + NO_RESET_WAIT
    return max(resets + AFTER_RESET, now + 60)


def session_env():
    return {k: v for k, v in os.environ.items()
            if k.upper() not in CLEARED and not k.upper().startswith(CLEARED_PREFIX)}


def claude_exe():
    return os.path.join(os.environ["USERPROFILE"], ".local", "bin", "claude.exe")


REVIEW_OFF = "Review is off for this ticket: no /code-review; the Status says `built, not reviewed`"
CLICKS_OFF = "Clicks are off for this ticket: no browser; write `not clicked (switched off)` under Comments"
TICKS = ("build", "review", "clicks")


def prompt(ws, ticket, review=True, clicks=True):
    """The ticket's `/implement` line, the settings' rules line, and one line per tick that is off."""
    lines = [f"/implement {ws['tickets']}\\{ticket.file}", ws["rules"]]
    lines += ([] if review else [REVIEW_OFF]) + ([] if clicks else [CLICKS_OFF])
    return "\n\n".join(lines)


def carry_on_prompt(ws, ticket, why):
    """The prompt a stopped session carries on with (`--resume`)."""
    return (f"You were stopped partway through `{ws['tickets']}\\{ticket.file}` ({why}). "
            "Carry on from where you stopped, under the same rules.")


def hours(seconds):
    """A span for a stop's reason: "3 hours", or "5 s" under an hour (as tests set it)."""
    return f"{seconds / 3600:g} hours" if seconds >= 3600 else f"{seconds:g} s"


def limit_notice(nn, who, until):
    at = time.strftime("%H:%M", time.localtime(until))
    return f"Usage limit on {who or 'this account'}: /login carries {nn} on, or it waits until {at}"


def keep_awake(on):
    """Keeps Windows awake while a run lasts (this thread's request, released when it ends)."""
    if sys.platform == "win32":
        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0))


def kill_tree(pid):
    """Ends a process and every process it started."""
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                   stdin=subprocess.DEVNULL, creationflags=checks.NO_WINDOW)


class Runner:
    def __init__(self, ws):
        self.ws = ws
        self.lock = threading.Lock()
        self.run = None  # the run this program is working on, None when idle
        self.waiting = set()  # this run's tickets not started yet, ticked on
        self.left_out = set()  # this run's tickets ticked off before they started
        self.ticks = {}  # a not yet started ticket's Review and Clicks ticks: {nn: {"review": bool, "clicks": bool}}
        self.live = None  # the running session's ticket and latest tool line: {"ticket": nn, "tool": {...}}
        login = ws.get("login") or {}  # a test copy of the login files (the sample's limit run); the real ones otherwise
        self.login = account.Login(login.get("claude_json", account.CLAUDE_JSON),
                                   login.get("credentials", account.CREDENTIALS))
        self.account = None  # the account last written to this run's record
        self.noting = threading.Lock()  # the run's thread and its login watcher both note the account
        self.usage = record.last_usage()  # the header's 5-hour and weekly use, its account and when seen
        self.usage_written = float("-inf")  # when usage was last written to the run record (monotonic)

    def note_account(self, run, force=False):
        """Writes the current account to the run record when it changed (or always, at a session's start)."""
        with self.noting:
            now = self.login.current()
            if force or now != self.account:
                self.account = now
                record.event(run, "account", account=now)

    def note_usage(self, run, u):
        """Keeps a session's latest 5-hour and weekly use, seen now, for the header; writes it to the run
        record when the numbers or the account changed, or every USAGE_EVERY seconds so a restart knows
        when they were last seen."""
        if not u:
            return
        who, t = self.login.current(), time.monotonic()
        old = self.usage or {}
        changed = old.get("account") != who or any(old.get(k) != u[k] for k in account.WINDOWS)
        if changed or t - self.usage_written >= USAGE_EVERY:
            record.event(run, "usage", account=who, **u)
            self.usage_written = t
        self.usage = {**u, "account": who, "seen": record.now()}

    def _watch_login(self, run, done):
        while not done.wait(LOGIN_CHECK_SECONDS):
            self.note_account(run)

    @property
    def busy(self):
        return self.run is not None

    def start(self, numbers, review_off=(), clicks_off=()):
        with self.lock:
            if self.run:
                return None
            self.run = record.new_run()
            self.waiting, self.left_out = set(numbers), set()
            self.ticks = {n: {"review": n not in review_off, "clicks": n not in clicks_off} for n in numbers}
        order = tickets.run_order(numbers)
        threading.Thread(target=self._run, args=(self.run, order, [n for n in order if n in review_off],
                                                 [n for n in order if n in clicks_off]), daemon=True).start()
        return self.run

    def set_tick(self, nn, which, on):
        """A waiting ticket's Build, Review or Clicks tick during the run; False once it has started, when
        it is not in the run, or for Review and Clicks while its Build tick is off."""
        with self.lock:
            if not self.run or which not in TICKS or nn not in self.waiting | self.left_out:
                return False
            if which == "build":
                (self.waiting if on else self.left_out).add(nn)
                (self.left_out if on else self.waiting).discard(nn)
            elif nn in self.waiting:
                self.ticks[nn][which] = on
            else:
                return False
            record.event(self.run, "tick", ticket=nn, tick=which, on=on)
            return True

    def _take(self, nn):
        """Takes a ticket off the waiting list as its turn comes: its Review and Clicks ticks, now locked,
        or None if it was left out."""
        with self.lock:
            if nn in self.left_out:
                self.left_out.discard(nn)
                return None
            self.waiting.discard(nn)
            return self.ticks.pop(nn, {"review": True, "clicks": True})

    def _run(self, run, numbers, review_off=(), clicks_off=()):
        keep_awake(True)
        done = threading.Event()
        finished = False
        try:
            record.event(run, "run started", workspace=self.ws["name"], tickets=numbers,
                         review_off=list(review_off), clicks_off=list(clicks_off))
            self.account = None
            self.note_account(run)
            threading.Thread(target=self._watch_login, args=(run, done), daemon=True).start()
            text = checks.run_check(self.ws)
            record.write_text(run, "baseline-check.txt", text)
            base = checks.read(self.ws, text)
            record.event(run, "baseline", failing=base.failing, summary=base.summary)
            folder = os.path.join(self.ws["repo"], self.ws["tickets"])
            skipped = set()
            for nn in numbers:
                ticks = self._take(nn)
                if ticks is None:
                    continue
                now = {t.number: t for t in tickets.list_tickets(folder)}
                if nn not in now:
                    record.event(run, "run stopped", why=f"ticket {nn} not found")
                    return
                ticket = now[nn]
                verdict, blocker = tickets.gate(ticket.blocked_by, {n: t.status for n, t in now.items()}, skipped)
                if verdict == "skip":
                    skipped.add(nn)
                    record.event(run, "ticket skipped", ticket=nn, title=ticket.title, blocker=blocker,
                                 why=f"blocked by {blocker}, " + ("skipped" if blocker in skipped else "held"))
                    continue
                if verdict == "stop":
                    status = now[blocker].status if blocker in now else "no such ticket"
                    why = f"{nn} is blocked by {blocker}, not built ({status})"
                    record.event(run, "ticket blocked", ticket=nn, title=ticket.title, blocker=blocker, why=why)
                    record.event(run, "run stopped", why=why)
                    return
                state, why = self._ticket(run, ticket, base, ticks)
                if why:
                    record.event(run, "run stopped", why=why)
                    return
            record.event(run, "run finished")
            finished = True
        except Exception as e:  # the run stops, the program and the page stay up
            record.event(run, "run stopped", why=f"{type(e).__name__}: {e}")
        finally:
            done.set()
            keep_awake(False)
            with self.lock:
                self.run = None
                self.waiting, self.left_out, self.ticks, self.live = set(), set(), {}, None
        if finished:  # outside the run's try: a notice that fails is its own record, never a stop
            try:
                notice.send(run, "finish", notice.finish_text(record.fold(record.read_events(run))))
            except Exception as e:
                record.event(run, "notice", what="finish", ok=False, error=f"{type(e).__name__}: {e}")

    def _ticket(self, run, ticket, base, ticks):
        """Builds and checks one ticket under its Review and Clicks ticks; returns its state and, if the
        run must stop, why."""
        repo, nn = self.ws["repo"], ticket.number
        began = time.monotonic()
        old_head, dirty_before = checks.head(repo), checks.dirty(repo)
        record.event(run, "ticket started", ticket=nn, title=ticket.title, file=ticket.file,
                     status=ticket.status, head=old_head, review=ticks["review"], clicks=ticks["clicks"])

        exit_code, s, too_long, stopped = self._sessions(run, ticket, prompt(self.ws, ticket, **ticks))
        seconds = round(time.monotonic() - began)
        if stopped:
            label, why = stopped
            record.event(run, "ticket finished", ticket=nn, state="STOPPED", failed=[label], seconds=seconds)
            return "STOPPED", why
        if too_long:
            why = f"{nn} ran too long ({hours(TOO_LONG)})"
            record.event(run, "ticket finished", ticket=nn, state="STOPPED", failed=["Ran too long"], seconds=seconds)
            return "STOPPED", why
        record.event(run, "stage", ticket=nn, stage="Checks")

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
        state = "FAILED" if failed else tickets.built_badge(after.status)
        record.event(run, "ticket finished", ticket=nn, state=state, failed=failed,
                     seconds=round(time.monotonic() - began))
        return state, (f"{nn} failed its checks: {', '.join(failed)}" if failed else None)

    def _sessions(self, run, ticket, text):
        """Runs the ticket's session; a usage limit waits for the reset or a new login, a refused login
        waits for a new login, a lost connection tries again every OFFLINE_RETRY seconds; each then carries
        the same session on with `--resume`, up to CARRY_ONS times. Returns the last session's exit code,
        its stream, whether it ran too long, and, if the run must stop, (the ticket's failed label, why)."""
        nn, carry_ons, resume, worked, fresh_prompt = ticket.number, 0, None, 0.0, text
        offline_since = None  # when the connection was first lost, for OFFLINE_GIVE_UP
        while True:
            began = time.monotonic()  # TOO_LONG counts the ticket's sessions together, not its waits
            exit_code, s, too_long = self._session(run, ticket, text, resume=resume, n=carry_ons + 1,
                                                   budget=max(1.0, TOO_LONG - worked))
            lasted = time.monotonic() - began
            worked += lasted
            if lasted >= OFFLINE_RETRY:  # a session that worked this long had its connection back
                offline_since = None
            reply_file = f"{nn}-reply.md"
            record.write_text(run, reply_file, s.reply or "")
            what = stream.interrupted(s, clean=exit_code == 0 and not s.is_error)
            record.event(run, "session ended", ticket=nn, exit=exit_code, session_id=s.session_id,
                         is_error=s.is_error, reply_file=reply_file, limit=s.limit, login=s.login,
                         offline=s.offline)
            if too_long or not what:
                return exit_code, s, too_long, None
            if not s.session_id and what == "limit":
                return exit_code, s, too_long, ("No session to carry on",
                                                f"{nn} hit a usage limit with no session id to carry on")
            if carry_ons >= CARRY_ONS:
                return exit_code, s, too_long, ("Interrupted too often",
                                                f"{nn} was interrupted too often ({CARRY_ONS} carry-ons)")
            if what == "offline":
                if offline_since is None:
                    offline_since = time.time()
                if time.time() - offline_since >= OFFLINE_GIVE_UP:
                    return exit_code, s, too_long, ("No connection",
                                                    f"{nn}: no connection for {hours(OFFLINE_GIVE_UP)}")
                why = self._wait_offline(run, nn, s)
            else:
                offline_since = None
                why = self._wait_limit(run, nn, s) if what == "limit" else self._wait_login(run, nn, s)
                if why is None:
                    return exit_code, s, too_long, ("Login refused",
                                                    f"{nn}: no new login within {hours(LOGIN_WAIT)}")
            carry_ons += 1
            # A session that never named its id (refused before it began) starts the ticket afresh.
            resume = s.session_id
            text = carry_on_prompt(self.ws, ticket, WHY[what]) if resume else fresh_prompt
            record.event(run, "session carried on", ticket=nn, session_id=resume, carry_on=carry_ons, why=why)

    def _wait_offline(self, run, nn, s):
        """Shows the lost connection and waits OFFLINE_RETRY seconds; returns why the wait ended."""
        start = time.time()
        until = start + OFFLINE_RETRY
        record.event(run, "no connection", ticket=nn, text=s.offline[:300], until=until)
        while time.time() < until:  # in steps, so a clock changed by sleep or hibernation is caught up
            time.sleep(max(0, min(60, until - time.time())))
        record.event(run, "no connection over", ticket=nn, why="trying again",
                     seconds=round(time.time() - start))
        return "trying again"

    def _wait_login(self, run, nn, s):
        """Shows the refused login and waits for a new one (another account, or the same one logged in
        again), looking every LOGIN_WAIT_CHECK seconds, up to LOGIN_WAIT; returns why the wait ended, or
        None when no new login came."""
        login, start = self.login.stamp(), time.time()
        until = start + LOGIN_WAIT
        record.event(run, "login refused", ticket=nn, account=login[0], text=s.login[:300], until=until)
        why = None
        while time.time() < until:
            time.sleep(max(0, min(LOGIN_WAIT_CHECK, until - time.time())))
            now = self.login.stamp()
            if now[0] and now != login:
                self.note_account(run)
                why = "the login changed"
                break
        record.event(run, "login over", ticket=nn, why=why or "no new login", seconds=round(time.time() - start))
        return why

    def _wait_limit(self, run, nn, s):
        """Shows LIMIT and waits until 3 minutes after the reset or until the login changes from the one at
        the limit (taken then, so a token refreshed during the session is not a change), looking every
        LOGIN_CHECK_SECONDS; returns which ended the wait."""
        login, start = self.login.stamp(), time.time()
        who = login[0]
        until = limit_until(s.resets)
        record.event(run, "limit", ticket=nn, account=who, text=s.limit, resets=s.resets, until=until)
        try:
            notice.send(run, "limit", limit_notice(nn, who, until))
        except Exception as e:  # a notice that fails is its own record, never a stop
            record.event(run, "notice", what="limit", ok=False, error=f"{type(e).__name__}: {e}")
        while time.time() < until:
            time.sleep(max(0, min(LOGIN_CHECK_SECONDS, until - time.time())))
            now = self.login.stamp()
            if now[0] and now != login:
                self.note_account(run)
                why = "the login changed"
                break
        else:
            why = "the reset passed"
        record.event(run, "limit over", ticket=nn, why=why, seconds=round(time.time() - start))
        return why

    def _session(self, run, ticket, text, resume=None, n=1, budget=TOO_LONG):
        """Runs one session of the ticket on the prompt `text` (carrying on session `resume` when given; `n`
        numbers its stream files; `budget` is the seconds the ticket has left before it ran too long);
        returns its exit code, its stream and whether it ran too long."""
        nn = ticket.number
        empty = record.path(run, "empty-stdin.txt")
        record.write_text(run, "empty-stdin.txt", "")
        ask = (["--resume", resume] if resume else []) + ["-p", text]
        cmd = [*(self.ws.get("claude") or [claude_exe()]), *ask, "--permission-mode", "dontAsk",
               "--settings", SESSION_SETTINGS, "--chrome", "--output-format", "stream-json", "--verbose"]
        s = stream.Stream()
        too_long = threading.Event()
        suffix = "" if n == 1 else f"-{n}"
        out = record.retry(lambda: open(record.path(run, f"{nn}-session{suffix}.jsonl"), "a", encoding="utf-8"))
        err = record.retry(lambda: open(record.path(run, f"{nn}-session{suffix}.err"), "w", encoding="utf-8"))
        timer = None
        try:
            with open(empty, "rb") as stdin:
                p = subprocess.Popen(cmd, cwd=self.ws["repo"], env=session_env(), stdin=stdin,
                                     stdout=subprocess.PIPE, stderr=err or subprocess.DEVNULL,
                                     creationflags=checks.NO_WINDOW)
            record.event(run, "session started", ticket=nn, pid=p.pid, prompt=text, resume=resume)
            record.event(run, "stage", ticket=nn, stage=s.stage)
            with self.lock:
                self.live = {"ticket": nn, "tool": None}
            self.note_account(run, force=True)

            def end_it():
                too_long.set()
                record.event(run, "ran too long", ticket=nn, seconds=TOO_LONG)
                kill_tree(p.pid)
            timer = threading.Timer(budget, end_it)
            timer.daemon = True
            timer.start()
            for raw in p.stdout:
                line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                if out:
                    out.write(line + "\n")
                    out.flush()
                stage = s.stage
                obj = stream.read_line(s, line)
                if s.stage != stage:
                    record.event(run, "stage", ticket=nn, stage=s.stage)
                with self.lock:
                    self.live = {"ticket": nn, "tool": s.tool}
                if obj and obj.get("type") == "rate_limit_event":
                    self.note_usage(run, s.usage)
            code = p.wait()
            p.stdout.close()
            if code != 0:  # a login refused or a connection lost before any result line says so on stderr
                stream.read_error_text(s, record.read_text(run, f"{nn}-session{suffix}.err"))
            return code, s, too_long.is_set()
        finally:
            if timer:
                timer.cancel()
            for f in (out, err):
                if f:
                    f.close()
