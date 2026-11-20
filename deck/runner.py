"""One run: the check's baseline, then per ticked ticket, in number order, a fresh `claude -p` session
and the five checks. A failed check, a blocker not built, a ticket that ran too long or Stop stops the
run; Carry on re-checks the ticket it stopped at, resumes its session if it was stopped mid-work, and
goes on."""
import ctypes
import datetime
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
TOO_LONG = 8 * 3600  # seconds of one session before its tree is ended and the run stops
TAIL_EVERY = 0.5  # seconds between two reads of a running session's stream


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


def prompt(ws, ticket, review=True, clicks=True):
    """The ticket's `/implement` line, the settings' rules line, and one line per tick that is off."""
    lines = [f"/implement {ws['tickets']}\\{ticket.file}", ws["rules"]]
    lines += ([] if review else [REVIEW_OFF]) + ([] if clicks else [CLICKS_OFF])
    return "\n\n".join(lines)


def carry_prompt(ws, ticket, why):
    """The prompt of a session carried on with `--resume`."""
    return (f"You were stopped partway through `{ws['tickets']}\\{ticket.file}` ({why}). "
            "Carry on from where you stopped, under the same rules.")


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
    """The ticket a run stopped at, as its last start recorded it, and the ticks it was started with."""
    info = plan["started"]
    return (tickets.Ticket(plan["ticket"], info["file"], info.get("title", ""), info.get("status", "")),
            {"review": info.get("review", True), "clicks": info.get("clicks", True)})


def session_command(text, resume=None):
    return ([claude_exe(), "-p", text] + (["--resume", resume] if resume else [])
            + ["--permission-mode", "dontAsk", "--settings", SESSION_SETTINGS, "--chrome",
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
        self.proc = None  # the running session's process, None between sessions
        self.stopping = False  # Stop was clicked: nothing more starts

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

    def _drive(self, run, work):
        """Runs `work` (which returns why the run stops, or None when it is done) on this thread."""
        keep_awake(True)
        try:
            why = work()
            if why:
                record.event(run, "run stopped", why=why)
            else:
                record.event(run, "run finished")
        except Exception as e:  # the run stops, the program and the page stay up
            record.event(run, "run stopped", why=f"{type(e).__name__}: {e}")
        finally:
            keep_awake(False)
            with self.lock:
                self.run, self.proc, self.stopping = None, None, False
                self.waiting, self.left_out, self.ticks = set(), set(), {}

    def _baseline(self, run):
        text = checks.run_check(self.ws)
        record.write_text(run, "baseline-check.txt", text)
        base = checks.read(self.ws, text)
        record.event(run, "baseline", failing=base.failing, summary=base.summary)
        return base

    def _run(self, run, numbers, review_off=(), clicks_off=()):
        def work():
            record.event(run, "run started", workspace=self.ws["name"], tickets=numbers,
                         review_off=list(review_off), clicks_off=list(clicks_off))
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
            if plan["recheck"]:
                why = self._recheck(run, plan, base)
                if why:
                    return why
            return self._loop(run, plan["rest"], base, set(plan["skipped"]))
        self._drive(run, work)

    def _loop(self, run, numbers, base, skipped):
        """Builds `numbers` in order; returns why the run stops, or None when all are through."""
        folder = os.path.join(self.ws["repo"], self.ws["tickets"])
        for nn in numbers:
            if self.stopping:
                return STOP_WHY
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
                             review=ticks["review"], clicks=ticks["clicks"], carried_on=bool(carry),
                             **({"session_id": sid} if sid else {}))
            text = (None if adopted else carry_prompt(self.ws, ticket, carry["why"]) if sid
                    else prompt(self.ws, ticket, **ticks))
            state, why, failed, details, spent = self._try(run, ticket, base, tree, spent, text, sid, carry,
                                                           adopted, info.get("t"))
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
                           record.read_text(run, f"{nn}-check.txt"), record.read_text(run, f"{nn}-reply.md"), **ticks))
        # An adopted fix's time counts from its own start: the ticket session's is already in `spent`.
        since = (carry.get("session") or {}).get("t") if adopted else None
        state, why, failed, details, spent = self._try(run, ticket, base, tree, spent, text, sid, carry, adopted,
                                                       since, fix=True)
        if state == "FAILED":
            why = f"{nn} failed its checks after its fix session: {', '.join(failed)}"
            if not self.stopping:  # a second failure: Windows is told (ticket 06 sends it)
                record.event(run, "notice due", ticket=nn, what="second failure", text=f"Stopped: {why}")
        return state, why

    def _try(self, run, ticket, base, tree, spent, text, resume, carry, adopted, since=None, fix=False):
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
            exit_code, s, too_long = self._watch(run, nn, adopted, carry["session"], known_id=resume, fix=fix)
        else:
            exit_code, s, too_long = self._session(run, ticket, text, resume=resume, fix=fix)
        if s.reply or not resume:  # a stopped session's empty reply never hides the one before it
            record.write_text(run, f"{name}-reply.md", s.reply or "")
        record.event(run, "session ended", ticket=nn, exit=exit_code, session_id=s.session_id,
                     is_error=s.is_error, reply_file=f"{name}-reply.md", fix=fix)
        seconds = spent + round(time.monotonic() - began)
        if self.stopping:  # Stop ended it (or it ended as Stop came): Carry on re-checks it
            record.event(run, "ticket stopped", ticket=nn, why=STOP_WHY, seconds=seconds,
                         session_id=s.session_id or resume)
            return "STOPPED", STOP_WHY, [], {}, seconds
        if too_long:
            why = f"{nn} ran too long ({TOO_LONG // 3600} hours)" if TOO_LONG >= 3600 else f"{nn} ran too long ({TOO_LONG} s)"
            record.event(run, "ticket finished", ticket=nn, state="STOPPED", failed=["Ran too long"], seconds=seconds)
            return "STOPPED", why, [], {}, seconds
        if fix:
            record.event(run, "fix stage", ticket=nn, stage=stream.FIX_STAGES[-1])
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

    def _session(self, run, ticket, text, resume=None, fix=False):
        """Runs the ticket's session (its fix session, with `fix`) on the prompt `text` (carrying on
        session `resume` if given); returns its exit code, its stream and whether it ran too long."""
        p, started = self._start(run, ticket.number, session_command(text, resume), text, resume, fix=fix)
        return self._watch(run, ticket.number, p, started, fix=fix)

    def _start(self, run, nn, command, text, resume=None, fix=False):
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
            with open(empty, "rb") as stdin:
                p = subprocess.Popen(command, cwd=self.ws["repo"], env=session_env(), stdin=stdin,
                                     stdout=out or subprocess.DEVNULL, stderr=err or subprocess.DEVNULL,
                                     creationflags=detached_flags())
        finally:
            for f in (out, err):
                if f:
                    f.close()
        started = {"ticket": nn, "pid": p.pid, "created": created(p.pid), "stream": f"{name}.jsonl",
                   "stream_from": offset, "prompt": text, **({"resume": resume} if resume else {}),
                   **({"fix": True} if fix else {})}
        record.event(run, "session started", **started)
        return p, dict(started, t=record.now())

    def _watch(self, run, nn, p, started, known_id=None, fix=False):
        """Follows a session to its end through the stream it writes (`started`: its "session started"
        event), ending it at Stop or after TOO_LONG from its start; a fix session's stages go to the record
        as its stream reaches them. Returns its exit code, its stream and whether it ran too long."""
        s = stream.Stream()
        stage = stream.FIX_STAGES[0]
        too_long = threading.Event()
        with self.lock:
            self.proc, stop_now = p, self.stopping
        if stop_now:  # Stop came while it was starting
            kill_tree(p.pid)

        def end_it():
            too_long.set()
            record.event(run, "ran too long", ticket=nn, seconds=TOO_LONG)
            kill_tree(p.pid)
        timer = threading.Timer(max(0.0, TOO_LONG - (time.time() - wall(started.get("t")))), end_it)
        timer.daemon = True
        timer.start()
        offset = started.get("stream_from")
        file = started.get("stream") or f"{nn}-session.jsonl"
        tail = stream.Tail(record.path(run, file), offset) if offset is not None else None
        try:
            while True:
                ended = p.poll() is not None
                for line in (tail.lines(final=ended) if tail else []):
                    had_id = s.session_id
                    obj = stream.read_line(s, line)
                    if s.session_id and not had_id and s.session_id != known_id:  # where it was, should it be stopped
                        record.event(run, "session id", ticket=nn, session_id=s.session_id)
                    if fix and (now := stream.fix_stage(obj, stage)) != stage:
                        stage = now
                        record.event(run, "fix stage", ticket=nn, stage=stage)
                if ended:
                    return p.wait(), s, too_long.is_set()
                time.sleep(TAIL_EVERY)
        finally:
            with self.lock:
                self.proc = None
            timer.cancel()
