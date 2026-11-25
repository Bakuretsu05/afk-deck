import os
import shutil
import stat
import subprocess
import sys
import unittest
from unittest import mock

from deck import record, runner, stream
from deck.checks import COMMIT, STATUS, UNCOMMITTED, CheckOutput
from deck.tickets import Ticket

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def tool(name, **inp):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": inp}]}}


class FixStage(unittest.TestCase):
    def test_tools_move_the_stage_forward_never_back(self):
        s = stream.FIX_STAGES[0]
        s = stream.fix_stage(tool("Read", file_path="x"), s)
        self.assertEqual(s, "Reading what failed")
        s = stream.fix_stage(tool("Edit", file_path="x"), s)
        self.assertEqual(s, "Fixing")
        s = stream.fix_stage(tool("Skill", skill="code-review"), s)
        self.assertEqual(s, "Reviewing the fix")
        s = stream.fix_stage(tool("Write", file_path="y"), s)
        self.assertEqual(s, "Reviewing the fix")
        s = stream.fix_stage(tool("PowerShell", command='git -C "C:\\r" commit -F msg.txt'), s)
        self.assertEqual(s, "Committing")

    def test_a_line_with_no_tool_keeps_the_stage(self):
        self.assertEqual(stream.fix_stage({"type": "result", "result": "ok"}, "Fixing"), "Fixing")
        self.assertEqual(stream.fix_stage(None, "Fixing"), "Fixing")
        self.assertEqual(stream.fix_stage(tool("Bash", command="git status"), "Fixing"), "Fixing")


def run_events(*more):
    return [{"t": "a", "event": "run started", "tickets": ["02", "03"]},
            {"t": "a", "event": "baseline", "failing": [], "summary": "2 of 2 samples answer"},
            {"t": "b", "event": "ticket started", "ticket": "02", "title": "T", "file": "02-t.md",
             "status": "ready-for-agent", "head": "aaa", "dirty_before": []},
            {"t": "c", "event": "session id", "ticket": "02", "session_id": "s-1"},
            {"t": "d", "event": "session ended", "ticket": "02", "exit": 0, "session_id": "s-1",
             "reply_file": "02-reply.md"},
            {"t": "d", "event": "check", "ticket": "02", "check": COMMIT, "passed": False, "detail": "aaa to aaa"},
            {"t": "e", "event": "ticket finished", "ticket": "02", "state": "FAILED", "failed": [COMMIT]},
            {"t": "f", "event": "fix started", "ticket": "02", "failed": [COMMIT], "details": {COMMIT: "aaa to aaa"}},
            *more]


class FoldFix(unittest.TestCase):
    def test_a_fix_keeps_what_failed_and_shows_fixing(self):
        t = record.fold(run_events({"t": "g", "event": "fix stage", "ticket": "02", "stage": "Fixing"},
                                   {"t": "h", "event": "fix stage", "ticket": "02", "stage": "Reading what failed"}))["tickets"]["02"]
        self.assertEqual(t["state"], "FIXING")
        self.assertEqual(t["first"]["checks"][0]["name"], COMMIT)
        self.assertEqual(t["first"]["reply_file"], "02-reply.md")
        self.assertEqual(t["checks"], [])
        self.assertNotIn("session_id", t)  # the ticket session's id is not the fix session's
        self.assertEqual([s["stage"] for s in t["fix"]["stages"]], ["Reading what failed", "Fixing"])

    def test_both_tries_are_listed_with_their_replies(self):
        t = record.fold(run_events(
            {"t": "g", "event": "session ended", "ticket": "02", "exit": 0, "reply_file": "02-fix-reply.md", "fix": True},
            {"t": "h", "event": "ticket finished", "ticket": "02", "state": "FAILED", "failed": [COMMIT, UNCOMMITTED]},
            {"t": "h", "event": "run stopped", "why": "02 failed its checks after its fix session"}))["tickets"]["02"]
        self.assertEqual([(x["kind"], x["state"], x["reply_file"]) for x in t["tries"]],
                         [("Ticket session", "FAILED", "02-reply.md"), ("Fix session", "FAILED", "02-fix-reply.md")])
        self.assertEqual(t["tries"][1]["failed"], [COMMIT, UNCOMMITTED])

    def test_a_fix_that_passes_is_fixed(self):
        t = record.fold(run_events(
            {"t": "h", "event": "ticket finished", "ticket": "02", "state": "FIXED", "failed": []}))["tickets"]["02"]
        self.assertEqual(t["state"], "FIXED")

    def test_a_fix_carried_on_keeps_what_it_was_started_for(self):
        t = record.fold(run_events(
            {"t": "g", "event": "session id", "ticket": "02", "session_id": "fix-1"},
            {"t": "h", "event": "ticket stopped", "ticket": "02", "why": "Stop clicked", "session_id": "fix-1"},
            {"t": "h", "event": "run stopped", "why": "Stop clicked"},
            {"t": "i", "event": "run carried on", "ticket": "02"},
            {"t": "i", "event": "ticket rechecked", "ticket": "02"},
            {"t": "j", "event": "recheck finished", "ticket": "02", "failed": [COMMIT]},
            {"t": "j", "event": "fix started", "ticket": "02", "failed": [COMMIT], "carried_on": True,
             "session_id": "fix-1"}))["tickets"]["02"]
        self.assertEqual((t["state"], t["session_id"], t["fix"]["t"]), ("FIXING", "fix-1", "f"))
        self.assertEqual(t["first"]["reply_file"], "02-reply.md")


class CarryPlanFix(unittest.TestCase):
    def test_a_fix_that_failed_is_on_the_plan(self):
        plan = record.carry_plan(run_events(
            {"t": "h", "event": "ticket finished", "ticket": "02", "state": "FAILED", "failed": [COMMIT]},
            {"t": "h", "event": "run stopped", "why": "x"}))
        self.assertEqual((plan["ticket"], plan["state"]), ("02", "FAILED"))
        self.assertEqual(plan["fix"], {"failed": [COMMIT], "details": {COMMIT: "aaa to aaa"}})
        self.assertEqual(plan["rest"], ["03"])

    def test_a_program_that_died_mid_fix_stopped_there(self):
        plan = record.carry_plan(run_events(
            {"t": "g", "event": "session started", "ticket": "02", "pid": 7, "fix": True,
             "stream": "02-fix-session.jsonl", "stream_from": 0}))
        self.assertEqual((plan["ticket"], plan["state"], plan["why"]), ("02", "FIXING", "the program stopped"))
        self.assertEqual(plan["session"]["stream"], "02-fix-session.jsonl")

    def test_no_fix_yet_is_none(self):
        plan = record.carry_plan(run_events()[:7] + [{"t": "e", "event": "run stopped", "why": "x"}])
        self.assertEqual(plan["state"], "FAILED")
        self.assertIsNone(plan["fix"])


class FixPrompt(unittest.TestCase):
    ws = {"tickets": "tickets", "rules": "Read RULES.md first.",
          "check": {"command": ["C:\\py\\python.exe", "-B", "check.py"]}}

    def test_it_names_what_failed_the_output_the_reply_and_the_record(self):
        text = runner.fix_prompt(self.ws, Ticket("06", "06-x.md"), [COMMIT, UNCOMMITTED],
                                 {COMMIT: "abc1234 to abc1234", UNCOMMITTED: "?? once.txt"},
                                 "Row 2, value missing\n1 of 2 samples answer\n", "I made once.txt.")
        self.assertTrue(text.startswith("Fix session for `tickets\\06-x.md`"))
        for part in ("Read RULES.md first.", "- New commit: abc1234 to abc1234", "- Nothing uncommitted: ?? once.txt",
                     "python.exe -B check.py", "Row 2, value missing", "I made once.txt.",
                     "**Status:** built (unattended run, fixed by a fix session, <YYYY-MM-DD>)",
                     "Fixed by a fix session: New commit, Nothing uncommitted; changed <files>; commit <hash>",
                     "Ticket 06, fix session: New commit, Nothing uncommitted", "/code-review"):
            self.assertIn(part, text)
        self.assertNotIn("/implement", text)

    def test_its_ticks_carry_over(self):
        text = runner.fix_prompt(self.ws, Ticket("06", "06-x.md"), [COMMIT], {}, "", "", review=False, clicks=False)
        self.assertIn(runner.REVIEW_OFF, text)
        self.assertIn(runner.CLICKS_OFF, text)
        self.assertIn("built, not reviewed (unattended run, fixed by a fix session", text)
        self.assertNotIn("/code-review on the fix", text)
        self.assertIn("(no reply)", text)


class FixFlow(unittest.TestCase):
    """The runner's fix session on a real git repo, its sessions made up."""

    def setUp(self):
        self.repo = os.path.join(ROOT, "out", "test-fix-session")
        if os.path.exists(self.repo):  # git's objects are read-only
            shutil.rmtree(self.repo, onerror=lambda f, p, e: (os.chmod(p, stat.S_IWRITE), f(p)))
        os.makedirs(os.path.join(self.repo, "tickets"))
        self.ticket_file = os.path.join(self.repo, "tickets", "06-a.md")
        self.write(self.ticket_file, "# 06: A\n\n**Status:** ready-for-agent\n")
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "t")
        self.git("config", "user.email", "t@example.invalid")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "start")
        self.head = self.git("rev-parse", "HEAD").strip()
        self.ws = {"name": "w", "repo": self.repo, "tickets": "tickets", "rules": "r",
                   "check": {"command": [sys.executable, "-c", "print('1 of 1 samples answer')"],
                             "failing": r"^Row (\d+),", "summary": "samples answer"}}
        self.events, self.texts = [], {}
        for target, fake in (("event", lambda run, kind, **f: self.events.append((kind, f))),
                             ("write_text", lambda run, name, text: self.texts.__setitem__(name, text)),
                             ("read_text", lambda run, name: self.texts.get(name))):
            p = mock.patch.object(runner.record, target, fake)
            p.start()
            self.addCleanup(p.stop)
        q = mock.patch.object(runner.notice, "send")  # never a real Windows notice from a test
        self.send = q.start()
        self.addCleanup(q.stop)
        self.r = runner.Runner(self.ws)
        self.r.run = "run-x"
        self.sessions = []  # each: its prompt, resume and fix
        self.acts = []  # what each made-up session does to the tree, in turn

    def session(self, run, ticket, text, resume=None, fix=False, **_):
        self.sessions.append({"text": text, "resume": resume, "fix": fix})
        act = self.acts.pop(0) if self.acts else None
        if act:
            act()
        return 0, stream.Stream(session_id=f"s-{len(self.sessions)}", reply=f"reply {len(self.sessions)}"), False

    def write(self, path, text):
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)

    def git(self, *args):
        return subprocess.run(["git", "-C", self.repo, *args], check=True, capture_output=True, text=True).stdout

    def leave_it_uncommitted(self):
        self.write(os.path.join(self.repo, "once.txt"), "made to fail once\n")

    def fix_it(self):
        self.git("add", "once.txt")
        self.git("commit", "-q", "-m", "Ticket 06, fix session: New commit")
        self.write(self.ticket_file, "# 06: A\n\n**Status:** built (unattended run, fixed by a fix session, 2026-11-20)\n")
        self.git("commit", "-q", "-am", "Ticket 06, fix session: New commit")

    def kinds(self, kind):
        return [f for k, f in self.events if k == kind]

    def test_a_ticket_failed_once_is_fixed_by_its_fix_session(self):
        self.r._session = self.session
        self.acts = [self.leave_it_uncommitted, self.fix_it]
        state, why = self.r._ticket("run-x", Ticket("06", "06-a.md", "A", "ready-for-agent"), CheckOutput(),
                                    {"review": True, "clicks": True})
        self.assertEqual((state, why), ("FIXED", None))
        self.assertEqual([s["fix"] for s in self.sessions], [False, True])
        self.assertIsNone(self.sessions[1]["resume"])  # a fresh session, not the ticket's resumed
        fix_text = self.sessions[1]["text"]
        self.assertTrue(fix_text.startswith("Fix session for `tickets\\06-a.md`"))
        self.assertIn("reply 1", fix_text)  # the ticket session's reply
        self.assertIn("?? once.txt", fix_text)  # what the failed check saw
        started = self.kinds("fix started")[0]
        self.assertEqual(started["failed"], [COMMIT, STATUS, UNCOMMITTED])
        self.assertEqual([f["state"] for f in self.kinds("ticket finished")], ["FAILED", "FIXED"])
        self.assertEqual(self.kinds("session ended")[1]["reply_file"], "06-fix-reply.md")
        self.assertEqual(self.texts["06-fix-reply.md"], "reply 2")
        self.assertIn("06-fix-check.txt", self.texts)
        self.assertEqual(self.kinds("fix stage")[-1]["stage"], "Checks again")
        self.assertEqual(self.kinds("notice due"), [])
        self.send.assert_not_called()

    def test_a_second_failure_stops_the_run_and_tells_windows(self):
        self.r._session = self.session
        self.acts = [self.leave_it_uncommitted]
        state, why = self.r._ticket("run-x", Ticket("06", "06-a.md", "A", "ready-for-agent"), CheckOutput(),
                                    {"review": False, "clicks": True})
        self.assertEqual(state, "FAILED")
        self.assertEqual(why, f"06 failed its checks after its fix session: {COMMIT}, {STATUS}, {UNCOMMITTED}")
        self.assertEqual(len(self.sessions), 2)  # one fix only
        self.assertIn(runner.REVIEW_OFF, self.sessions[1]["text"])  # under the ticket's ticks
        self.assertEqual(self.kinds("notice due")[0]["what"], "second failure")  # the phone reads this one
        self.send.assert_called_once_with("run-x", "second failure", f"Stopped: {why}")

    def test_a_ticket_that_passes_gets_no_fix(self):
        def build():
            self.write(self.ticket_file, "# 06: A\n\n**Status:** built (2026-11-20)\n")
            self.git("commit", "-q", "-am", "Ticket 06")
        self.r._session = self.session
        self.acts = [build]
        self.assertEqual(self.r._ticket("run-x", Ticket("06", "06-a.md", "A", "ready-for-agent"), CheckOutput(),
                                        {"review": True, "clicks": True}), ("BUILT", None))
        self.assertEqual(len(self.sessions), 1)

    def plan(self, state, fix=None, session_id="s-1"):
        return {"ticket": "06", "state": state, "recheck": True, "session_id": session_id, "why": "Stop clicked",
                "seconds": 40, "failed": [COMMIT], "fix": fix, "session": None,
                "started": {"file": "06-a.md", "title": "A", "status": "ready-for-agent",
                            "head": self.head, "dirty_before": [], "review": True, "clicks": True}}

    def test_carry_on_after_a_failed_fix_stays_stopped(self):
        self.r._session = self.session
        why = self.r._recheck("run-x", self.plan("FAILED", fix={"failed": [COMMIT], "details": {}}), CheckOutput())
        self.assertEqual(why, f"06 still fails its checks after its fix session: {COMMIT}, {STATUS}")
        self.assertEqual(self.sessions, [])

    def test_carry_on_after_a_fix_that_failed_finds_it_fixed_since(self):
        self.r._session = self.session
        self.leave_it_uncommitted()
        self.fix_it()
        self.assertIsNone(self.r._recheck("run-x", self.plan("FAILED", fix={"failed": [COMMIT], "details": {}}),
                                          CheckOutput()))
        self.assertEqual(self.kinds("ticket finished")[-1]["state"], "FIXED")

    def test_a_failure_with_no_fix_yet_gets_its_fix_on_carry_on(self):
        self.r._session = self.session
        self.acts = [self.fix_it]
        self.leave_it_uncommitted()
        self.assertIsNone(self.r._recheck("run-x", self.plan("FAILED"), CheckOutput()))
        self.assertEqual([s["fix"] for s in self.sessions], [True])
        self.assertIsNone(self.sessions[0]["resume"])

    def test_a_fix_stopped_mid_work_carries_on_its_own_session(self):
        self.r._session = self.session
        self.acts = [self.fix_it]
        self.leave_it_uncommitted()
        self.assertIsNone(self.r._recheck("run-x", self.plan("STOPPED", fix={"failed": [COMMIT], "details": {}},
                                                             session_id="fix-1"), CheckOutput()))
        self.assertEqual(self.sessions, [{"text": self.sessions[0]["text"], "resume": "fix-1", "fix": True}])
        self.assertIn("You were stopped partway through", self.sessions[0]["text"])
        self.assertEqual(self.kinds("fix started")[0]["carried_on"], True)
        self.assertEqual(self.kinds("ticket finished")[-1]["state"], "FIXED")

    def test_a_fix_session_left_running_by_a_program_that_died_is_watched_as_a_fix(self):
        watched = []
        self.r._session = lambda *a, **k: self.fail("an adopted fix starts no session")
        self.r._watch = lambda run, nn, p, sess, known_id=None, fix=False: watched.append(fix) or (
            0, stream.Stream(session_id="fix-1", reply="fixed"), False)
        self.leave_it_uncommitted()
        self.fix_it()
        plan = dict(self.plan("FIXING", fix={"failed": [COMMIT], "details": {}}, session_id=None),
                    session={"pid": 42, "stream": "06-fix-session.jsonl", "stream_from": 0})
        state, why = self.r._ticket("run-x", Ticket("06", "06-a.md", "A", "ready-for-agent"), CheckOutput(),
                                    {"review": True, "clicks": True}, carry=plan, adopted=mock.Mock(pid=42))
        self.assertEqual((state, why, watched), ("FIXED", None, [True]))
        self.assertEqual(self.kinds("fix started"), [])  # the record already has it

    def test_stop_during_the_checks_of_a_failed_ticket_starts_no_fix(self):
        self.r._session = self.session
        # Stop lands after the session ended, while its checks run.
        orig = self.r._checks
        self.r._checks = lambda *a, **k: (setattr(self.r, "stopping", True), orig(*a, **k))[1]
        self.acts = [self.leave_it_uncommitted]
        state, why = self.r._ticket("run-x", Ticket("06", "06-a.md", "A", "ready-for-agent"), CheckOutput(),
                                    {"review": True, "clicks": True})
        self.assertEqual(state, "FAILED")
        self.assertEqual(len(self.sessions), 1)
        self.assertEqual(self.kinds("fix started"), [])


if __name__ == "__main__":
    unittest.main()
