"""One run: the check's baseline, then per ticked ticket, in number order, a fresh `claude -p` session
and the five checks. A usage limit, a refused login or a lost connection waits, then carries the same
session on. A failed check, a blocker not built, a ticket that ran too long or Stop stops the run;
Carry on re-checks the ticket it stopped at, resumes its session if it was stopped mid-work, and
goes on."""
import ctypes
import datetime
import os
import subprocess
import sys
import threading
import time

from deck import account, checks, chrome, endrun, notice, record, stream, tickets

# Markers that make this PC's app control deny a `claude` started from inside another (exit 400, a popup).
CLEARED = ("AI_AGENT", "__PM_AI_MONITORED", "CLAUDECODE", "CLAUDE_PID")
CLEARED_PREFIX = "CLAUDE_CODE_"
SESSION_SETTINGS = os.path.join(record.ROOT, "session-settings.json")
TOO_LONG = 8 * 3600  # seconds a ticket's sessions work, together, before its tree is ended and the run stops
TAIL_EVERY = 0.5  # seconds between two reads of a running session's stream
LOGIN_CHECK_SECONDS = 20  # between looks at the login while a run lasts
USAGE_EVERY = 300  # seconds: unchanged usage is still written this often, to keep its seen time
AFTER_RESET = 180  # seconds after a limit's reset before its session carries on
NO_RESET_WAIT = 1800  # seconds a limit waits when no rate_limit_event named its reset
CARRY_ONS = 30  # carry-ons on one ticket before the run stops (interrupted too often)
OFFLINE_RETRY = 600  # seconds between tries while the connection is lost
OFFLINE_GIVE_UP = 3 * 3600  # seconds without a connection before the run stops
LOGIN_WAIT_CHECK = 60  # seconds between looks at the login while a refused login waits
LOGIN_WAIT = 12 * 3600  # seconds a refused login waits for a new /login before the run stops
CHROME = "No Chrome"  # the label a session stopped for Chrome carries to its ticket
WHY = {"limit": "a usage limit", "login": "a refused login", "offline": "a lost connection"}


def limit_until(resets, now=None):
    """When a limit's wait ends (Unix seconds): 3 minutes after the reset, at least a minute from now; half
    an hour from now when the reset is unknown."""
    now = time.time() if now is None else now
    if not resets:
        return now + NO_RESET_WAIT
    return max(resets + AFTER_RESET, now + 60)



def wall(t):
    """A record time (ISO 8601) as Unix seconds; now when it is missing or unreadable."""
    try:
        return datetime.datetime.fromisoformat(t).timestamp()
    except (TypeError, ValueError):
        return time.time()


def session_env():
    return {k: v for k, v in os.environ.items()
            if k.upper() not in CLEARED and not k.upper().startswith(CLEARED_PREFIX)}


def claude_exe():
    return os.path.join(os.environ["USERPROFILE"], ".local", "bin", "claude.exe")


REVIEW_OFF = "Review is off for this ticket: no /code-review; the Status says `built, not reviewed`"
CLICKS_OFF = "Clicks are off for this ticket: no browser; write `not clicked (switched off)` under Comments"
TICKS = ("build", "review", "clicks")
STOP_WHY = "Stop clicked"
# The models a ticket's sessions may run on, with the page's names, and the efforts.
MODELS = {"claude-opus-5-5": "Opus 5.5", "claude-sonnet-5-5": "Sonnet 5.5", "claude-haiku-5-5": "Haiku 5.5",
          "claude-fable-5-2": "Fable 5.2"}
EFFORTS = ("low", "medium", "high", "xhigh", "max")
DEFAULT_MODEL = {"model": "claude-opus-5-5", "effort": "medium"}  # the settings entry's `model` when missing
PICKS = ("model", "effort")


def valid_pick(which, value):
    """Whether `value` is one of the models (which "model") or efforts (which "effort")."""
    return (which == "model" and value in MODELS) or (which == "effort" and value in EFFORTS)


def default_model(ws):
    """The settings entry's default model and effort, each DEFAULT_MODEL's when missing or not known."""
    got = ws.get("model") if isinstance(ws.get("model"), dict) else {}
    return {k: got[k] if valid_pick(k, got.get(k)) else DEFAULT_MODEL[k] for k in PICKS}


def chosen(default, own):
    """The model and effort a ticket's sessions run on: its own pick of each, else the run's default."""
    own = own or {}
    return {k: own[k] if valid_pick(k, own.get(k)) else default[k] for k in PICKS}


def prompt(ws, ticket, review=True, clicks=True):
    """The ticket's `/implement` line, the settings' rules line, and one line per tick that is off; with
    Clicks on in a workspace that clicks, what to do when no browser answers."""
    lines = [f"/implement {ws['tickets']}\\{ticket.file}", ws["rules"]]
    lines += ([] if review else [REVIEW_OFF]) + ([] if clicks else [CLICKS_OFF])
    lines += [endrun.CLICKS_SKIP] if clicks and chrome.wanted(ws) else []
    return "\n\n".join(lines)


def carry_prompt(ws, ticket, why):
    """The prompt of a session carried on with `--resume`."""
    return (f"You were stopped partway through `{ws['tickets']}\\{ticket.file}` ({why}). "
            "Carry on from where you stopped, under the same rules.")


carry_on_prompt = carry_prompt  # ticket 07's name for it, the same words


def hours(seconds):
    """A span for a stop's reason: "3 hours", or "5 s" under an hour (as tests set it)."""
    return f"{seconds / 3600:g} hours" if seconds >= 3600 else f"{seconds:g} s"


def limit_notice(nn, who, until):
    at = time.strftime("%H:%M", time.localtime(until))
    return f"Usage limit on {who or 'this account'}: /login carries {nn} on, or it waits until {at}"


FIX_OUTPUT = 4000  # characters kept of the end of the check's output in a fix session's prompt


def fixed_status(review=True):
    return f"**Status:** built{', not reviewed' if not review else ''} (unattended run, fixed by a fix session, <YYYY-MM-DD>)"


def fix_prompt(ws, ticket, failed, details, check_output, reply, review=True, clicks=True):
    """The prompt of a ticket's one fix session: what failed (each check with what it saw), the check's
    output and the ticket session's reply, under the ticket's ticks, and the record it must leave."""
    what = ", ".join(failed)
    cmd = " ".join(os.path.basename(c) if i == 0 else c for i, c in enumerate(ws.get("check", {}).get("command", [])))
    out = (check_output or "").strip()
    out = ("...\n" + out[-FIX_OUTPUT:]) if len(out) > FIX_OUTPUT else out
    lines = [
        f"Fix session for `{ws['tickets']}\\{ticket.file}`: its session ended and its checks failed. Read "
        "what failed and its reply below, fix it (code included), run the workspace's check"
        + (", run /code-review on the fix" if review else "") + ", and commit. This is its one fix: "
        "if it still fails, the run stops.",
        ws["rules"],
        *([] if review else [REVIEW_OFF]), *([] if clicks else [CLICKS_OFF]),
        "What failed:\n" + "\n".join(f"- {n}" + (f": {details[n]}" if details.get(n) else "") for n in failed),
        f"The workspace's check (`{cmd}`) printed:\n```\n{out or '(nothing)'}\n```",
        "The ticket session's reply:\n" + ((reply or "").strip() or "(no reply)"),
        "Leave this record:\n"
        f"- the ticket's Status line `{fixed_status(review)}`\n"
        f"- under its Comments: `Fixed by a fix session: {what}; changed <files>; commit <hash>`, naming "
        "the files you changed and the short hash of the commit holding the fix\n"
        f"- every commit's subject `Ticket {ticket.number}, fix session: {what}` (commit the fix, then the "
        "Status and Comments naming its hash), and nothing left uncommitted",
    ]
    return "\n\n".join(lines)


def stopped_ticket(plan):
    """The ticket a run stopped at, as its last start recorded it, and the ticks, model and effort it was
    started with (a run recorded before them: the run's default)."""
    info = plan["started"]
    use = chosen(plan.get("model") or DEFAULT_MODEL, {k: info.get(k) for k in PICKS})
    return (tickets.Ticket(plan["ticket"], info["file"], info.get("title", ""), info.get("status", "")),
            {"review": info.get("review", True), "clicks": info.get("clicks", True), **use})


def session_command(text, resume=None, model=None):
    """A session's command: `model` ({"model", "effort"}, DEFAULT_MODEL if None) gives its --model and --effort."""
    model = model or DEFAULT_MODEL
    return ([claude_exe(), "-p", text] + (["--resume", resume] if resume else [])
            + ["--model", model["model"], "--effort", model["effort"], "--permission-mode", "dontAsk", "--settings", SESSION_SETTINGS, "--chrome",
               "--output-format", "stream-json", "--verbose"])


def keep_awake(on):
    """Keeps Windows awake while a run lasts (this thread's request, released when it ends)."""
    if sys.platform == "win32":
        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0))


QUERY, SYNCHRONIZE, STILL_ACTIVE, INFINITE, WAIT_TIMEOUT = 0x1000, 0x00100000, 259, 0xFFFFFFFF, 0x102
# A job's extended limits (QueryInformationJobObject class 9): LimitFlags sits at byte 16.
JOB_EXTENDED_LIMITS, LIMIT_FLAGS_AT, BREAKAWAY_OK, SILENT_BREAKAWAY_OK = 9, 16, 0x800, 0x1000
CREATE_BREAKAWAY_FROM_JOB = 0x01000000


def _kernel32():
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32")
    k.OpenProcess.restype, k.OpenProcess.argtypes = wintypes.HANDLE, (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    k.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    k.WaitForSingleObject.restype, k.WaitForSingleObject.argtypes = wintypes.DWORD, (wintypes.HANDLE, wintypes.DWORD)
    k.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(ctypes.c_ulonglong),) * 4
    k.IsProcessInJob.argtypes = (wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL))
    k.GetCurrentProcess.restype = wintypes.HANDLE
    k.QueryInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                            ctypes.c_void_p)
    return k


K32 = _kernel32() if sys.platform == "win32" else None


def _exit_code(h):
    code = ctypes.c_ulong()
    return code.value if K32.GetExitCodeProcess(h, ctypes.byref(code)) else None


def _created(h):
    t = [ctypes.c_ulonglong() for _ in range(4)]
    return t[0].value if K32.GetProcessTimes(h, *(ctypes.byref(x) for x in t)) else None


def created(pid):
    """When process `pid` was created (a Windows FILETIME, a number), or None. With its pid it names one
    process: Windows gives an ended process's number to others."""
    if not K32 or not pid:
        return None
    h = K32.OpenProcess(QUERY, False, pid)
    if not h:
        return None
    try:
        return _created(h)
    finally:
        K32.CloseHandle(h)


class Adopted:
    """A session the program did not start: one a program that died left running. Has the `pid`, `poll`
    and `wait` of a Popen, read through a handle taken while it runs (so its exit code is kept)."""

    def __init__(self, pid, handle):
        self.pid, self.handle = pid, handle

    def poll(self):
        if K32.WaitForSingleObject(self.handle, 0) == WAIT_TIMEOUT:
            return None
        return self.wait()  # ended, or the wait failed: never a loop that cannot end

    def wait(self):
        K32.WaitForSingleObject(self.handle, INFINITE)
        code = _exit_code(self.handle)
        return 1 if code in (None, STILL_ACTIVE) else code

    def close(self):
        if K32 and self.handle:
            K32.CloseHandle(self.handle)
            self.handle = None

    __del__ = close


def adopt(pid, created_at=None):
    """The running process `pid`, if it is the one the record names (created when it says, when it says);
    None when it has ended or the number is another process's now."""
    if not K32 or not pid:
        return None
    h = K32.OpenProcess(QUERY | SYNCHRONIZE, False, pid)
    if not h:
        return None
    if _exit_code(h) != STILL_ACTIVE or (created_at is not None and _created(h) != created_at):
        K32.CloseHandle(h)
        return None
    return Adopted(pid, h)


def alive(pid, created_at=None):
    """Whether process `pid` (created at `created_at`, if given) is still running."""
    p = adopt(pid, created_at)
    if p:
        p.close()
    return bool(p)


def detached_flags():
    """How a session starts so it outlives the program: no window, its own process group, and out of the
    program's job when it is in one that lets a child leave (a job's end would end the session too)."""
    flags = checks.NO_WINDOW | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    if not K32:
        return flags
    in_job = ctypes.c_long()
    if K32.IsProcessInJob(K32.GetCurrentProcess(), None, ctypes.byref(in_job)) and in_job.value:
        info = (ctypes.c_ubyte * 256)()
        if K32.QueryInformationJobObject(None, JOB_EXTENDED_LIMITS, info, ctypes.sizeof(info), None):
            limits = int.from_bytes(bytes(info[LIMIT_FLAGS_AT:LIMIT_FLAGS_AT + 4]), "little")
            if limits & BREAKAWAY_OK and not limits & SILENT_BREAKAWAY_OK:
                flags |= CREATE_BREAKAWAY_FROM_JOB
    return flags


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
        self.own = {}  # a not yet started ticket's own model and effort, those it picked: {nn: {"model": id}}
        self.default = dict(DEFAULT_MODEL)  # the run's default model and effort, read at Start
        self.proc = None  # the running session's process, None between sessions
        self.stopping = False  # Stop was clicked: nothing more starts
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

    def start(self, numbers, review_off=(), clicks_off=(), own=None):
        """Starts a run of `numbers`; `own`: a ticket's own model and effort, {nn: {"model", "effort"}},
        each left out for the run's default (the settings entry's, read now)."""
        with self.lock:
            if self.run:
                return None
            self.run = record.new_run()
            self.waiting, self.left_out = set(numbers), set()
            self.ticks = {n: {"review": n not in review_off, "clicks": n not in clicks_off} for n in numbers}
            picked = {n: {k: v for k, v in ((own or {}).get(n) or {}).items() if valid_pick(k, v)} for n in numbers}
            self.own = {n: o for n, o in picked.items() if o}
            self.default = default_model(self.ws)
        order = tickets.run_order(numbers)
        threading.Thread(target=self._run, args=(self.run, order, [n for n in order if n in review_off],
                                                 [n for n in order if n in clicks_off]), daemon=True).start()
        return self.run

    def stop(self):
        """Ends the running session's process tree, its work left in the tree; nothing after it starts.
        False when no run is going or Stop was already clicked."""
        with self.lock:
            if not self.run or self.stopping:
                return False
            self.stopping = True
            run, proc = self.run, self.proc
        record.event(run, "stop asked", pid=proc.pid if proc else None)
        if proc and proc.poll() is None:  # never a number Windows may have given another process
            kill_tree(proc.pid)
        return True

    def carry_on(self):
        """Carries on the latest run that did not finish; its id, or None when a run is going or none
        can carry on."""
        with self.lock:
            if self.run:
                return None
            run = record.latest_run()
            plan = record.carry_plan(record.read_events(run)) if run else None
            sess = (plan or {}).get("session") or {}
            if not plan or alive(sess.get("pid"), sess.get("created")):  # never two sessions on one tree
                return None
            self._take_over(run, plan)
        threading.Thread(target=self._carry, args=(run, plan), daemon=True).start()
        return run

    def recover(self):
        """On the program's start: the latest run that did not finish, rebuilt from its record (a torn last
        line closed and recorded first). A session it left running is adopted and watched to its end, then
        checked as usual, and the run goes on; otherwise the run stays stopped, with Carry on. Returns the
        adopted run's id, or None."""
        with self.lock:
            run = None if self.run else record.latest_run()
            if not run:
                return None
            record.mend(run)
            plan = record.carry_plan(record.read_events(run))
            sess = (plan or {}).get("session")
            if not sess or plan["state"] not in ("RUNNING", "FIXING") or sess.get("ticket") != plan["ticket"] or not plan["started"]:
                return None
            proc = adopt(sess.get("pid"), sess.get("created"))
            if not proc:
                return None
            self._take_over(run, plan)
        threading.Thread(target=self._adopt, args=(run, plan, proc), daemon=True).start()
        return run

    def _take_over(self, run, plan):
        """Makes `run` this program's run again, its waiting tickets and their ticks as its record has them."""
        self.run, self.stopping, self.proc = run, False, None
        self.left_out = set(plan["left_out"])
        self.waiting = set(plan["rest"]) - self.left_out
        self.ticks = {n: dict(plan["ticks"][n]) for n in plan["rest"]}
        self.own = {n: dict(plan["own"][n]) for n in plan["rest"] if plan.get("own", {}).get(n)}
        self.default = dict(plan.get("model") or DEFAULT_MODEL)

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

    def set_own(self, nn, which, value):
        """A waiting ticket's own model or effort (`value` None: back to the default) during the run; False
        once it has started, when it is not in the run, or for a model or effort not known."""
        with self.lock:
            if (not self.run or which not in PICKS or nn not in self.waiting | self.left_out
                    or (value is not None and not valid_pick(which, value))):
                return False
            own = self.own.setdefault(nn, {})
            if value is None:
                own.pop(which, None)
            else:
                own[which] = value
            record.event(self.run, "own pick", ticket=nn, pick=which, value=value)
            return True

    def _take(self, nn):
        """Takes a ticket off the waiting list as its turn comes: its Review and Clicks ticks and the model
        and effort it runs on (its own, else the run's default), now locked, or None if it was left out."""
        with self.lock:
            if nn in self.left_out:
                self.left_out.discard(nn)
                return None
            self.waiting.discard(nn)
            return {**self.ticks.pop(nn, {"review": True, "clicks": True}),
                    **chosen(self.default, self.own.pop(nn, None))}

    def _drive(self, run, work):
        """Runs `work` (which returns why the run stops, or None when it is done) on this thread."""
        keep_awake(True)
        done, finished = threading.Event(), False
        try:
            self.account = None
            threading.Thread(target=self._watch_login, args=(run, done), daemon=True).start()
            why = work() or self._end(run)
            if why:
                record.event(run, "run stopped", why=why)
            else:
                record.event(run, "run finished")
                finished = True
        except Exception as e:  # the run stops, the program and the page stay up
            record.event(run, "run stopped", why=f"{type(e).__name__}: {e}")
        finally:
            done.set()
            keep_awake(False)
            with self.lock:
                self.run, self.proc, self.stopping = None, None, False
                self.waiting, self.left_out, self.ticks, self.live, self.own = set(), set(), {}, None, {}
        if finished:  # outside the run's try: a notice that fails is its own record, never a stop
            try:
                notice.send(run, "finish", notice.finish_text(record.fold(record.read_events(run))))
            except Exception as e:
                record.event(run, "notice", what="finish", ok=False, error=f"{type(e).__name__}: {e}")

    def _baseline(self, run):
        text = checks.run_check(self.ws)
        record.write_text(run, "baseline-check.txt", text)
        base = checks.read(self.ws, text)
        record.event(run, "baseline", failing=base.failing, summary=base.summary)
        return base

    def _run(self, run, numbers, review_off=(), clicks_off=()):
        def work():
            record.event(run, "run started", workspace=self.ws["name"], tickets=numbers,
                         review_off=list(review_off), clicks_off=list(clicks_off), model=self.default,
                         own={n: dict(o) for n, o in self.own.items()})
            self.note_account(run)
            return self._loop(run, numbers, self._baseline(run), set())
        self._drive(run, work)

    def _base(self, run, plan):
        return (checks.CheckOutput(failing=list(plan["baseline"])) if plan["baseline"] is not None
                else self._baseline(run))

    def _adopt(self, run, plan, proc):
        """Watches the session a program that died left running, checks its ticket, and goes on."""
        def work():
            record.event(run, "run adopted", ticket=plan["ticket"], pid=proc.pid)
            base = self._base(run, plan)
            ticket, ticks = stopped_ticket(plan)
            why = self._ticket(run, ticket, base, ticks, carry=plan, adopted=proc)[1]
            return why or self._loop(run, plan["rest"], base, set(plan["skipped"]))
        self._drive(run, work)

    def _carry(self, run, plan):
        def work():
            record.event(run, "run carried on", ticket=plan["ticket"])
            base = self._base(run, plan)
            clicks = ((plan["started"] or {}).get("clicks", True))
            if plan["state"] == "CHROME" and plan["recheck"] and clicks and not self._chrome_ok(run, plan["ticket"]):
                return self._chrome_pause(run, plan["ticket"], session_id=plan["session_id"],
                                          seconds=plan["seconds"])
            if plan["recheck"]:
                why = self._recheck(run, plan, base)
                if why:
                    return why
            return self._loop(run, plan["rest"], base, set(plan["skipped"]))
        self._drive(run, work)

    def _loop(self, run, numbers, base, skipped):
        """Builds `numbers` in order; returns why the run stops, or None when all are through."""
        folder = os.path.join(self.ws["repo"], self.ws["tickets"])
        first = True
        for nn in numbers:
            if self.stopping:
                return STOP_WHY
            with self.lock:  # Start's check: any ticket of the run still to come clicks
                any_clicks = any(self.ticks.get(n, {}).get("clicks") for n in self.waiting)
            ticks = self._take(nn)
            if ticks is None:
                continue
            now = {t.number: t for t in tickets.list_tickets(folder)}
            if nn not in now:
                return f"ticket {nn} not found"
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
                return why
            if chrome.wanted(self.ws) and (ticks["clicks"] or (first and any_clicks)):
                if not self._chrome_ok(run, nn):
                    return self._chrome_pause(run, nn)
            first = False
            state, why = self._ticket(run, ticket, base, ticks)
            if why:
                return why
        return None  # a Stop after the last ticket's session leaves nothing to carry on: the run finished

    def _recheck(self, run, plan, base):
        """Checks the ticket a run stopped at, as its tree is now: passed, it counts as built (FIXED after a
        fix session); failed after its fix session, the run stays stopped; failed with no fix session yet,
        it gets its one; stopped mid-work, its session (or its fix session) carries on. Returns why the run
        stops, or None."""
        nn, info = plan["ticket"], plan["started"]
        ticket, ticks = stopped_ticket(plan)
        record.event(run, "ticket rechecked", ticket=nn)
        began = time.monotonic()
        details = {}
        failed = self._checks(run, ticket, info["head"], set(info.get("dirty_before", [])), base, details=details)
        if plan["state"] == "FAILED" and checks.CLEAN in plan["failed"]:  # no session since: still not clean
            failed.insert(0, checks.CLEAN)
            details.setdefault(checks.CLEAN, "its last session did not end cleanly")
        record.event(run, "recheck finished", ticket=nn, failed=failed)
        seconds = plan["seconds"] + round(time.monotonic() - began)
        if not failed:
            after = tickets.read_ticket(os.path.join(self.ws["repo"], self.ws["tickets"], ticket.file))
            record.event(run, "ticket finished", ticket=nn, state=self._passed(after.status, bool(plan.get("fix"))),
                         failed=[], seconds=seconds)
            return None
        if plan["state"] == "FAILED" and plan.get("fix"):
            record.event(run, "ticket finished", ticket=nn, state="FAILED", failed=failed, seconds=seconds)
            return f"{nn} still fails its checks after its fix session: {', '.join(failed)}"
        if self.stopping:
            if plan["state"] == "FAILED":
                record.event(run, "ticket finished", ticket=nn, state="FAILED", failed=failed, seconds=seconds)
            else:
                record.event(run, "ticket stopped", ticket=nn, why=STOP_WHY, seconds=seconds,
                             session_id=plan["session_id"])
            return STOP_WHY
        fix_for = (failed, details) if plan["state"] == "FAILED" else None
        return self._ticket(run, ticket, base, ticks, carry=dict(plan, seconds=seconds), fix_for=fix_for)[1]

    @staticmethod
    def _passed(status, fixed):
        """The badge of a ticket whose checks passed: FIXED after a fix session, unless it holds itself."""
        badge = tickets.built_badge(status)
        return "FIXED" if fixed and badge != "HELD" else badge

    def _ticket(self, run, ticket, base, ticks, carry=None, adopted=None, fix_for=None):
        """Builds and checks one ticket under its Review and Clicks ticks; a ticket that fails its checks
        gets one fix session, and a second failure stops the run. Returns its state and, if the run must
        stop, why. `carry`: the plan of a ticket carried on, whose session (or fix session, once one
        started) resumes where it was (a fresh one if it never had an id), checked against the tree from
        before its first session. `adopted`: the process of that session, left running by a program that
        died, watched from where its stream started instead of starting one. `fix_for`: (the checks that
        failed, what each saw) of a ticket whose fix session is still to start."""
        repo, nn = self.ws["repo"], ticket.number
        ticks = {**ticks, **chosen(self.default, ticks)}  # its model and effort, the run's default if none given
        if carry:
            info, sid, spent = carry["started"], carry["session_id"], carry["seconds"]
            old_head, dirty_before = info["head"], set(info.get("dirty_before", []))
        else:
            info, sid, spent = {}, None, 0
            old_head, dirty_before = checks.head(repo), checks.dirty(repo)
        tree = (old_head, dirty_before)
        fix = (carry or {}).get("fix")  # its fix session already started: that one carries on
        if fix is None and fix_for is None:  # its ticket session
            if not adopted:
                record.event(run, "ticket started", ticket=nn, title=ticket.title, file=ticket.file,
                             status=ticket.status, head=old_head, dirty_before=sorted(dirty_before),
                             review=ticks["review"], clicks=ticks["clicks"], model=ticks["model"],
                             effort=ticks["effort"], carried_on=bool(carry),
                             **({"session_id": sid} if sid else {}))
            text = (None if adopted else carry_prompt(self.ws, ticket, carry["why"]) if sid
                    else prompt(self.ws, ticket, review=ticks["review"], clicks=ticks["clicks"]))
            state, why, failed, details, spent = self._try(run, ticket, base, tree, spent, text, sid, carry,
                                                           adopted, info.get("t"), clicks=ticks["clicks"],
                                                           model=ticks)
            if state != "FAILED" or self.stopping:  # a Stop during the checks: Carry on gives it its fix
                return state, why
            fix_for, carry, adopted, sid = (failed, details), None, None, None
        if fix is None:  # its one fix session, fresh
            failed, details = fix_for
            fix = {"failed": failed, "details": details}
            record.event(run, "fix started", ticket=nn, failed=failed, details=details)
            sid = None
        elif not adopted:
            record.event(run, "fix started", ticket=nn, failed=fix["failed"], details=fix.get("details", {}),
                         carried_on=True, **({"session_id": sid} if sid else {}))
        text = (None if adopted else carry_prompt(self.ws, ticket, carry["why"]) if sid else
                fix_prompt(self.ws, ticket, fix["failed"], fix.get("details") or {},
                           record.read_text(run, f"{nn}-check.txt"), record.read_text(run, f"{nn}-reply.md"),
                           review=ticks["review"], clicks=ticks["clicks"]))
        # An adopted fix's time counts from its own start: the ticket session's is already in `spent`.
        since = (carry.get("session") or {}).get("t") if adopted else None
        state, why, failed, details, spent = self._try(run, ticket, base, tree, spent, text, sid, carry, adopted,
                                                       since, fix=True, clicks=ticks["clicks"], model=ticks)
        if state == "FAILED":
            why = f"{nn} failed its checks after its fix session: {', '.join(failed)}"
            if not self.stopping:  # a second failure: Windows is told; the phone reads `notice due`
                record.event(run, "notice due", ticket=nn, what="second failure", text=f"Stopped: {why}")
                notice.send(run, "second failure", f"Stopped: {why}")
        return state, why

    def _try(self, run, ticket, base, tree, spent, text, resume, carry, adopted, since=None, fix=False, clicks=False,
             model=None):
        """One session of a ticket, its ticket session or its fix session (`fix`), then its checks against
        `tree` (the head and uncommitted files from before its first session). Runs `text` (resuming
        session `resume` if given), or watches `adopted`, a process a program that died left running
        (`since`: its ticket's start, from when its time counts). Returns its state (STOPPED, FAILED, or
        the badge of one that passed: FIXED after a fix), why the run would stop (None when it passed), the
        checks that failed and what each saw, and the ticket's seconds so far."""
        nn = ticket.number
        name = f"{nn}-fix" if fix else nn
        began = time.monotonic()
        if adopted:  # the ticket's time counts from its start, before the program died
            began -= max(0.0, time.time() - wall(since))
        exit_code, s, too_long, stopped = self._sessions(run, ticket, text, resume=resume, fix=fix,
                                                         adopted=adopted, carry=carry, clicks=clicks, model=model)
        seconds = spent + round(time.monotonic() - began)
        if self.stopping:  # Stop ended it (or it ended as Stop came): Carry on re-checks it
            record.event(run, "ticket stopped", ticket=nn, why=STOP_WHY, seconds=seconds,
                         session_id=s.session_id or resume)
            return "STOPPED", STOP_WHY, [], {}, seconds
        if stopped and stopped[0] == CHROME:  # paused, its session kept: Carry on checks again
            return "CHROME", self._chrome_pause(run, nn, session_id=s.session_id or resume, seconds=seconds), \
                [], {}, seconds
        if stopped:
            label, why = stopped
            record.event(run, "ticket finished", ticket=nn, state="STOPPED", failed=[label], seconds=seconds)
            return "STOPPED", why, [], {}, seconds
        if too_long:
            why = f"{nn} ran too long ({hours(TOO_LONG)})"
            record.event(run, "ticket finished", ticket=nn, state="STOPPED", failed=["Ran too long"], seconds=seconds)
            return "STOPPED", why, [], {}, seconds
        if fix:
            record.event(run, "fix stage", ticket=nn, stage=stream.FIX_STAGES[-1])
        else:
            record.event(run, "stage", ticket=nn, stage="Checks")
        details = {}
        failed = self._checks(run, ticket, *tree, base, session=(exit_code, s), details=details, out_name=name)
        after = tickets.read_ticket(os.path.join(self.ws["repo"], self.ws["tickets"], ticket.file))
        state = "FAILED" if failed else self._passed(after.status, fix)
        seconds = spent + round(time.monotonic() - began)
        record.event(run, "ticket finished", ticket=nn, state=state, failed=failed, seconds=seconds)
        return state, (f"{nn} failed its checks: {', '.join(failed)}" if failed else None), failed, details, seconds

    def _checks(self, run, ticket, old_head, dirty_before, base, session=None, details=None, out_name=None):
        """The checks of a ticket against the tree from before its session; the names of those that
        failed (and in `details`, what each saw). `session` (exit code, stream) adds "ended cleanly"; a
        re-check has no session to judge. The check's output goes to `<out_name>-check.txt`."""
        repo, nn = self.ws["repo"], ticket.number
        failed = []
        details = {} if details is None else details

        def check(name, passed, detail=""):
            if not passed:
                failed.append(name)
                details[name] = detail
            record.event(run, "check", ticket=nn, check=name, passed=passed, detail=detail)

        if session:
            exit_code, s = session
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
        record.write_text(run, f"{out_name or nn}-check.txt", text)
        out = checks.read(self.ws, text)
        new = checks.new_failures(base.failing, out.failing)
        # No summary line means the check itself broke (a traceback has no failing rows either).
        check(checks.CHECK, not new and out.summary is not None,
              (f"new failing: {', '.join(new)}; " if new else "") + (out.summary or "no summary line"))
        return failed

    def _sessions(self, run, ticket, text, resume=None, fix=False, adopted=None, carry=None, clicks=False,
                  model=None):
        """Runs the ticket's session (its fix session, with `fix`; carrying on session `resume` if given;
        watching `adopted`, a session a program that died left running, instead of starting one); a usage
        limit waits for the reset or a new login, a refused login waits for a new login, a lost connection
        tries again every OFFLINE_RETRY seconds; each then carries the same session on with `--resume`, up
        to CARRY_ONS times, and Stop ends any wait. Returns the last session's exit code,
        its stream, whether it ran too long, and, if the run must stop, (the ticket's failed label, why)."""
        nn, carry_ons, worked, fresh_prompt = ticket.number, 0, 0.0, text
        reply_file = f"{nn}-fix-reply.md" if fix else f"{nn}-reply.md"
        offline_since = None  # when the connection was first lost, for OFFLINE_GIVE_UP
        while True:
            began = time.monotonic()  # TOO_LONG counts the ticket's sessions together, not its waits
            if adopted:
                exit_code, s, too_long = self._watch(run, nn, adopted, carry["session"], known_id=resume, fix=fix)
                adopted = None
            else:
                exit_code, s, too_long = self._session(run, ticket, text, resume=resume, n=carry_ons + 1,
                                                       budget=max(1.0, TOO_LONG - worked), model=model,
                                                       **({"fix": True} if fix else {}))
            lasted = time.monotonic() - began
            worked += lasted
            if lasted >= OFFLINE_RETRY:  # a session that worked this long had its connection back
                offline_since = None
            if s.reply or not resume:  # a stopped session's empty reply never hides the one before it
                record.write_text(run, reply_file, s.reply or "")
            what = stream.interrupted(s, clean=exit_code == 0 and not s.is_error)
            record.event(run, "session ended", ticket=nn, exit=exit_code, session_id=s.session_id,
                         is_error=s.is_error, reply_file=reply_file, fix=fix, limit=s.limit, login=s.login,
                         offline=s.offline)
            if too_long or not what or self.stopping:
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
            if self.stopping:  # Stop during the wait: Carry on re-checks it
                return exit_code, s, too_long, None
            if why == "the login changed" and clicks and chrome.wanted(self.ws) and not self._chrome_ok(run, nn):
                return exit_code, s, too_long, (CHROME, "")
            carry_ons += 1
            # A session that never named its id (refused before it began) starts the ticket afresh.
            resume = s.session_id or resume
            text = carry_on_prompt(self.ws, ticket, WHY[what]) if resume else fresh_prompt
            record.event(run, "session carried on", ticket=nn, session_id=resume, carry_on=carry_ons, why=why)

    def _end(self, run):
        """After the last ticket: one click pass if any built ticket skipped its clicks, then the summary
        session (Marvin's summary in the run record, the run's field notes entry committed in the records'
        repo). Neither stops the run; returns why it stops (Stop only), or None."""
        items = endrun.skipped_clicks(self.ws, record.fold(record.read_events(run)))
        if items and not self.stopping:
            numbers = [nn for nn, _ in items]
            if chrome.wanted(self.ws) and not self._chrome_ok(run, None):
                record.event(run, "click pass skipped", tickets=numbers, why="no Chrome")
            else:
                record.event(run, "click pass started", tickets=numbers)
                code, s, _ = self._session(run, tickets.Ticket("click-pass", ""), endrun.click_pass_prompt(self.ws, items))
                record.write_text(run, "click-pass-reply.md", s.reply or "")
                left = [nn for nn, _ in endrun.skipped_clicks(self.ws, record.fold(record.read_events(run)))]
                record.event(run, "click pass ended", exit=code, done=[n for n in numbers if n not in left], left=left)
        if self.stopping:
            return STOP_WHY
        repo = self.ws.get("records") or record.ROOT
        notes = os.path.join(repo, "field-notes", endrun.notes_file(run))
        summary = record.path(run, "summary.md")
        facts = endrun.digest(record.read_events(run))
        record.write_text(run, "facts.md", "\n".join(facts) + "\n")
        record.event(run, "summary started")
        code, s, _ = self._session(run, tickets.Ticket("summary", ""),
                                   endrun.summary_prompt(self.ws, run, facts, summary, notes), cwd=repo)
        record.event(run, "summary ended", exit=code, summary=os.path.exists(summary), notes=os.path.exists(notes),
                     notes_file=os.path.relpath(notes, repo))
        return STOP_WHY if self.stopping else None

    def _chrome_ok(self, run, nn):
        """Runs the Chrome check before `nn` and records it; whether one of this PC's browsers is listed."""
        record.write_text(run, "empty-stdin.txt", "")
        got = chrome.check(self.ws, claude_exe(), session_env(), record.path(run, "empty-stdin.txt"))
        record.event(run, "chrome check", ticket=nn, account=self.login.current(), **got)
        return got["ok"]

    def _chrome_pause(self, run, nn, **kept):
        """Pauses the run at `nn` for Chrome (CHROME, a Windows notice); returns why it stopped."""
        who = self.login.current()
        why = f"no Chrome for {who or 'this account'}"
        record.event(run, "chrome missing", ticket=nn, account=who, why=why, **kept)
        try:
            notice.send(run, "chrome", chrome.missing_text(who))
        except Exception as e:  # a notice that fails is its own record, never a stop
            record.event(run, "notice", what="chrome", ok=False, error=f"{type(e).__name__}: {e}")
        return why

    def _wait_offline(self, run, nn, s):
        """Shows the lost connection and waits OFFLINE_RETRY seconds; returns why the wait ended."""
        start = time.time()
        until = start + OFFLINE_RETRY
        record.event(run, "no connection", ticket=nn, text=s.offline[:300], until=until)
        why = "trying again"
        while time.time() < until:  # in steps, so a clock changed by sleep or hibernation is caught up
            self._nap(max(0, min(60, until - time.time())))
            if self.stopping:
                why = STOP_WHY
                break
        record.event(run, "no connection over", ticket=nn, why=why, seconds=round(time.time() - start))
        return why

    def _wait_login(self, run, nn, s):
        """Shows the refused login and waits for a new one (another account, or the same one logged in
        again), looking every LOGIN_WAIT_CHECK seconds, up to LOGIN_WAIT; returns why the wait ended, or
        None when no new login came."""
        login, start = self.login.stamp(), time.time()
        until = start + LOGIN_WAIT
        record.event(run, "login refused", ticket=nn, account=login[0], text=s.login[:300], until=until)
        why = None
        while time.time() < until:
            self._nap(max(0, min(LOGIN_WAIT_CHECK, until - time.time())))
            if self.stopping:
                why = STOP_WHY
                break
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
            self._nap(max(0, min(LOGIN_CHECK_SECONDS, until - time.time())))
            if self.stopping:
                why = STOP_WHY
                break
            now = self.login.stamp()
            if now[0] and now != login:
                self.note_account(run)
                why = "the login changed"
                break
        else:
            why = "the reset passed"
        record.event(run, "limit over", ticket=nn, why=why, seconds=round(time.time() - start))
        return why

    def _nap(self, seconds):
        """Sleeps `seconds`, waking early at Stop."""
        end = time.monotonic() + seconds
        while not self.stopping and time.monotonic() < end:
            time.sleep(min(1.0, max(0.0, end - time.monotonic())))

    def _session(self, run, ticket, text, resume=None, fix=False, n=1, budget=TOO_LONG, cwd=None, model=None):
        """Runs the ticket's session (its fix session, with `fix`) on the prompt `text` (carrying on
        session `resume` if given; `n` counts its carry-ons, `budget` is the seconds its ticket has left
        before it ran too long; `model` its model and effort, the run's default if None); returns its exit
        code, its stream and whether it ran too long."""
        command = session_command(text, resume, {k: (model or self.default)[k] for k in PICKS})
        if self.ws.get("claude"):  # a stand-in for claude (the sample's limit and offline runs)
            command = [*self.ws["claude"], *command[1:]]
        p, started = self._start(run, ticket.number, command, text, resume, fix=fix, **({"cwd": cwd} if cwd else {}))
        return self._watch(run, ticket.number, p, started, fix=fix, budget=budget)

    def _start(self, run, nn, command, text, resume=None, fix=False, cwd=None):
        """Starts a session detached from the program, its stream and stderr written by it straight to the
        run record (a fix session's to files of its own), so it outlives a program that dies; returns its
        process and its "session started" event (its pid, its process's creation time, its stream's file
        and the byte its stream starts at)."""
        name = f"{nn}-fix-session" if fix else f"{nn}-session"
        empty = record.path(run, "empty-stdin.txt")
        record.write_text(run, "empty-stdin.txt", "")
        out = record.retry(lambda: open(record.path(run, f"{name}.jsonl"), "ab"))
        err = record.retry(lambda: open(record.path(run, f"{name}.err"), "ab"))
        try:
            offset = out.tell() if out else None
            err_from = err.tell() if err else None
            with open(empty, "rb") as stdin:
                p = subprocess.Popen(command, cwd=cwd or self.ws["repo"], env=session_env(), stdin=stdin,
                                     stdout=out or subprocess.DEVNULL, stderr=err or subprocess.DEVNULL,
                                     creationflags=detached_flags())
        finally:
            for f in (out, err):
                if f:
                    f.close()
        started = {"ticket": nn, "pid": p.pid, "created": created(p.pid), "stream": f"{name}.jsonl",
                   "stream_from": offset, "err_from": err_from, "prompt": text, **({"resume": resume} if resume else {}),
                   **({"fix": True} if fix else {})}
        record.event(run, "session started", **started)
        self.note_account(run, force=True)
        return p, dict(started, t=record.now())

    def _watch(self, run, nn, p, started, known_id=None, fix=False, budget=TOO_LONG):
        """Follows a session to its end through the stream it writes (`started`: its "session started"
        event), ending it at Stop or `budget` seconds after its start; its stages (a fix session's own) go to
        the record as its stream reaches them, its latest tool to the page. Returns its exit code, its stream and whether it ran too long."""
        s = stream.Stream()
        stage = stream.FIX_STAGES[0]
        too_long = threading.Event()
        if not fix:
            record.event(run, "stage", ticket=nn, stage=s.stage)
        with self.lock:
            self.proc, stop_now = p, self.stopping
            self.live = {"ticket": nn, "tool": None}
        if stop_now:  # Stop came while it was starting
            kill_tree(p.pid)

        def end_it():
            too_long.set()
            record.event(run, "ran too long", ticket=nn, seconds=TOO_LONG)
            kill_tree(p.pid)
        timer = threading.Timer(max(0.0, budget - (time.time() - wall(started.get("t")))), end_it)
        timer.daemon = True
        timer.start()
        offset = started.get("stream_from")
        file = started.get("stream") or f"{nn}-session.jsonl"
        tail = stream.Tail(record.path(run, file), offset) if offset is not None else None
        try:
            while True:
                ended = p.poll() is not None
                for line in (tail.lines(final=ended) if tail else []):
                    had_id, was = s.session_id, s.stage
                    obj = stream.read_line(s, line)
                    if not fix and s.stage != was:
                        record.event(run, "stage", ticket=nn, stage=s.stage)
                    with self.lock:
                        self.live = {"ticket": nn, "tool": s.tool}
                    if obj and obj.get("type") == "rate_limit_event":
                        self.note_usage(run, s.usage)
                    if s.session_id and not had_id and s.session_id != known_id:  # where it was, should it be stopped
                        record.event(run, "session id", ticket=nn, session_id=s.session_id)
                    if fix and (now := stream.fix_stage(obj, stage)) != stage:
                        stage = now
                        record.event(run, "fix stage", ticket=nn, stage=stage)
                if ended:
                    code = p.wait()
                    if code != 0:  # a login refused or a connection lost before any result line says so
                        err = record.read_text(run, file[:-len(".jsonl")] + ".err") or ""
                        at = started.get("err_from")
                        stream.read_error_text(s, err.encode("utf-8")[at:].decode("utf-8", "replace") if at else err)
                    return code, s, too_long.is_set()
                time.sleep(TAIL_EVERY)
        finally:
            with self.lock:
                self.proc = None
            timer.cancel()
