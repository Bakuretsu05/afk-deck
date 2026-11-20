import os
import shutil
import stat
import subprocess
import sys
import unittest
from unittest import mock

from deck import record, runner
from deck.tickets import Ticket

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def started(nn, **kw):
    return {"t": "b", "event": "ticket started", "ticket": nn, "title": "T" + nn, "file": f"{nn}-t.md",
            "status": "ready-for-agent", "head": "aaa", "dirty_before": ["?? old.txt"], **kw}


def a_run(*more):
    return [{"t": "a", "event": "run started", "tickets": ["01", "03", "05", "07"], "clicks_off": ["07"]},
            {"t": "a", "event": "baseline", "failing": ["2"], "summary": "1 of 2 samples answer"},
            {"t": "b", "event": "tick", "ticket": "05", "tick": "build", "on": False}, *more]


class FoldStop(unittest.TestCase):
    def test_stop_marks_the_ticket_and_keeps_its_session_id(self):
        run = record.fold(a_run(
            started("01"),
            {"t": "c", "event": "session id", "ticket": "01", "session_id": "s-1"},
            {"t": "d", "event": "stop asked", "pid": 9},
            {"t": "e", "event": "ticket stopped", "ticket": "01", "why": "Stop clicked", "seconds": 40},
            {"t": "e", "event": "run stopped", "why": "Stop clicked"}))
        t = run["tickets"]["01"]
        self.assertEqual((t["state"], t["session_id"], t["failed"], t["seconds"]),
                         ("STOPPED", "s-1", ["Stop clicked"], 40))
        self.assertEqual(run["stopped"], {"t": "e", "why": "Stop clicked"})
        self.assertEqual(t["tries"], [{"t": "e", "kind": "Ticket session", "state": "STOPPED", "failed": ["Stop clicked"],
                                       "reply_file": None}])

    def test_stop_asked_shows_until_the_run_stops(self):
        run = record.fold(a_run(started("01"), {"t": "d", "event": "stop asked"}))
        self.assertEqual(run["stopping"], "d")
        self.assertIsNone(record.fold(a_run(started("01"), {"t": "d", "event": "stop asked"},
                                            {"t": "e", "event": "run stopped", "why": "x"}))["stopping"])

    def test_carry_on_clears_the_stop_and_a_recheck_records_a_try(self):
        run = record.fold(a_run(
            started("01"),
            {"t": "e", "event": "ticket stopped", "ticket": "01", "why": "Stop clicked", "seconds": 40},
            {"t": "e", "event": "run stopped", "why": "Stop clicked"},
            {"t": "f", "event": "run carried on", "ticket": "01"},
            {"t": "f", "event": "ticket rechecked", "ticket": "01"},
            {"t": "g", "event": "check", "ticket": "01", "check": "New commit", "passed": True},
            {"t": "g", "event": "recheck finished", "ticket": "01", "failed": []},
            {"t": "g", "event": "ticket finished", "ticket": "01", "state": "BUILT", "failed": [], "seconds": 41}))
        t = run["tickets"]["01"]
        self.assertIsNone(run["stopped"])
        self.assertEqual(t["state"], "BUILT")
        self.assertEqual([x["kind"] for x in t["tries"]], ["Ticket session", "Re-check"])
        self.assertEqual(t["tries"][1]["state"], "passed")


class CarryPlan(unittest.TestCase):
    def test_a_ticket_stopped_mid_work_is_rechecked_then_resumed(self):
        plan = record.carry_plan(a_run(
            started("01", review=False),
            {"t": "c", "event": "session id", "ticket": "01", "session_id": "s-1"},
            {"t": "e", "event": "ticket stopped", "ticket": "01", "why": "Stop clicked", "seconds": 40},
            {"t": "e", "event": "run stopped", "why": "Stop clicked"}))
        self.assertEqual((plan["ticket"], plan["recheck"], plan["session_id"], plan["why"], plan["state"]),
                         ("01", True, "s-1", "Stop clicked", "STOPPED"))
        self.assertEqual((plan["started"]["head"], plan["started"]["dirty_before"], plan["started"]["review"]),
                         ("aaa", ["?? old.txt"], False))
        self.assertEqual(plan["rest"], ["03", "05", "07"])
        self.assertEqual(plan["left_out"], ["05"])
        self.assertEqual(plan["ticks"]["07"], {"review": True, "clicks": False})
        self.assertEqual((plan["baseline"], plan["seconds"]), (["2"], 40))

    def test_the_last_start_of_a_carried_on_ticket_is_where_it_was(self):
        plan = record.carry_plan(a_run(
            started("01"),
            {"t": "c", "event": "session id", "ticket": "01", "session_id": "s-1"},
            {"t": "e", "event": "ticket stopped", "ticket": "01", "why": "Stop clicked", "seconds": 40},
            {"t": "e", "event": "run stopped", "why": "Stop clicked"},
            {"t": "f", "event": "run carried on", "ticket": "01"},
            started("01", carried_on=True, session_id="s-1"),
            {"t": "h", "event": "ticket stopped", "ticket": "01", "why": "Stop clicked", "seconds": 90},
            {"t": "h", "event": "run stopped", "why": "Stop clicked"}))
        self.assertEqual((plan["session_id"], plan["seconds"]), ("s-1", 90))

    def test_a_ticket_that_failed_its_checks_is_only_rechecked(self):
        plan = record.carry_plan(a_run(
            started("01"),
            {"t": "c", "event": "session ended", "ticket": "01", "exit": 0, "session_id": "s-1"},
            {"t": "d", "event": "ticket finished", "ticket": "01", "state": "FAILED", "failed": ["New commit"]},
            {"t": "d", "event": "run stopped", "why": "01 failed its checks: New commit"}))
        self.assertEqual((plan["ticket"], plan["state"], plan["recheck"]), ("01", "FAILED", True))

    def test_a_blocked_ticket_is_judged_again_at_its_turn(self):
        plan = record.carry_plan(a_run(
            {"t": "c", "event": "ticket blocked", "ticket": "01", "why": "01 is blocked by 00, not built"},
            {"t": "c", "event": "run stopped", "why": "01 is blocked by 00, not built"}))
        self.assertEqual((plan["ticket"], plan["recheck"]), ("01", False))
        self.assertEqual(plan["rest"], ["01", "03", "05", "07"])

    def test_a_stop_between_tickets_goes_on_with_the_next(self):
        plan = record.carry_plan(a_run(
            started("01"),
            {"t": "d", "event": "ticket finished", "ticket": "01", "state": "BUILT", "failed": []},
            {"t": "d", "event": "run stopped", "why": "Stop clicked"}))
        self.assertIsNone(plan["ticket"])
        self.assertEqual(plan["rest"], ["03", "05", "07"])

    def test_a_program_that_died_mid_ticket_carries_it_on(self):
        plan = record.carry_plan(a_run(started("01"), {"t": "c", "event": "session id", "ticket": "01", "session_id": "s-1"}))
        self.assertEqual((plan["ticket"], plan["state"], plan["why"]), ("01", "RUNNING", "the program stopped"))

    def test_a_finished_run_has_no_carry_on(self):
        self.assertIsNone(record.carry_plan(a_run({"t": "z", "event": "run finished"})))
        self.assertIsNone(record.carry_plan([]))


class Prompts(unittest.TestCase):
    def test_the_carry_on_prompt_is_worded_as_the_design_gives_it(self):
        ws = {"tickets": "tickets", "rules": "Read RULES.md first."}
        self.assertEqual(runner.carry_prompt(ws, Ticket("07", "07-a.md"), "Stop clicked"),
                         "You were stopped partway through `tickets\\07-a.md` (Stop clicked). "
                         "Carry on from where you stopped, under the same rules.")

    def test_a_resumed_session_names_its_session_id(self):
        cmd = runner.session_command("go on", resume="s-1")
        self.assertEqual(cmd[cmd.index("--resume") + 1], "s-1")
        self.assertNotIn("--resume", runner.session_command("go"))


class StopButton(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(runner.record, "event")
        p.start()
        self.addCleanup(p.stop)
        k = mock.patch.object(runner, "kill_tree")
        self.kill_tree = k.start()
        self.addCleanup(k.stop)
        self.r = runner.Runner({"name": "w"})

    def test_stop_ends_the_running_sessions_tree_once(self):
        self.r.run, self.r.proc = "run-x", mock.Mock(pid=4242, poll=lambda: None)
        self.assertTrue(self.r.stop())
        self.kill_tree.assert_called_once_with(4242)
        self.assertTrue(self.r.stopping)
        self.assertFalse(self.r.stop())
        self.kill_tree.assert_called_once()

    def test_stop_between_sessions_ends_nothing_and_stops_the_next_start(self):
        self.r.run = "run-x"
        self.assertTrue(self.r.stop())
        self.kill_tree.assert_not_called()

    def test_a_session_that_already_ended_is_not_killed(self):
        self.r.run, self.r.proc = "run-x", mock.Mock(pid=4242, poll=lambda: 0)
        self.assertTrue(self.r.stop())
        self.kill_tree.assert_not_called()

    def test_carry_on_is_refused_while_the_last_session_still_runs(self):
        with mock.patch.object(runner.record, "latest_run", return_value="r"), \
                mock.patch.object(runner.record, "read_events", return_value=a_run(
                    started("01"), {"t": "c", "event": "session started", "ticket": "01", "pid": os.getpid()})):
            self.assertIsNone(self.r.carry_on())

    def test_stop_with_no_run_is_refused(self):
        self.assertFalse(self.r.stop())


class Recheck(unittest.TestCase):
    """A ticket whose session committed just before Stop is not built again: its re-check passes."""

    def setUp(self):
        self.repo = os.path.join(ROOT, "out", "test-recheck")
        if os.path.exists(self.repo):  # git's objects are read-only
            shutil.rmtree(self.repo, onerror=lambda f, p, e: (os.chmod(p, stat.S_IWRITE), f(p)))
        os.makedirs(os.path.join(self.repo, "tickets"))
        self.ticket = os.path.join(self.repo, "tickets", "01-a.md")
        self.write(self.ticket, "# 01: A\n\n**Status:** ready-for-agent\n")
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "t")
        self.git("config", "user.email", "t@example.invalid")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "start")
        self.head = self.git("rev-parse", "HEAD").strip()
        self.ws = {"name": "w", "repo": self.repo, "tickets": "tickets", "rules": "r",
                   "check": {"command": [sys.executable, "-c", "print('1 of 1 samples answer')"],
                             "failing": r"^Row (\d+),", "summary": "samples answer"}}
        self.events = []
        p = mock.patch.object(runner.record, "event", lambda run, kind, **f: self.events.append((kind, f)))
        p.start()
        self.addCleanup(p.stop)
        w = mock.patch.object(runner.record, "write_text")
        w.start()
        self.addCleanup(w.stop)
        self.r = runner.Runner(self.ws)
        self.r.run = "run-x"
        self.sessions = []
        self.r._session = lambda *a, **k: self.sessions.append(k) or (0, mock.Mock(session_id="s-1", reply="ok", is_error=False), False)

    def write(self, path, text):
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)

    def git(self, *args):
        return subprocess.run(["git", "-C", self.repo, *args], check=True, capture_output=True, text=True).stdout

    def plan(self, state="STOPPED", failed=(), fix=None):
        return {"ticket": "01", "state": state, "recheck": True, "session_id": "s-1", "why": "Stop clicked",
                "seconds": 40, "failed": list(failed), "fix": fix, "started": {"file": "01-a.md", "title": "A", "status": "ready-for-agent",
                                           "head": self.head, "dirty_before": [], "review": True, "clicks": True}}

    def test_committed_before_stop_counts_as_built_with_no_session(self):
        self.write(self.ticket, "# 01: A\n\n**Status:** built (2026-11-20)\n")
        self.git("commit", "-q", "-am", "Ticket 01")
        self.assertIsNone(self.r._recheck("run-x", self.plan(), runner.checks.CheckOutput()))
        self.assertEqual(self.sessions, [])
        finished = [f for k, f in self.events if k == "ticket finished"]
        self.assertEqual(finished[-1]["state"], "BUILT")

    def test_stopped_mid_work_resumes_the_same_session(self):
        self.write(os.path.join(self.repo, "half.txt"), "half done\n")
        self.r._recheck("run-x", self.plan(), runner.checks.CheckOutput())
        self.assertEqual(self.sessions[0]["resume"], "s-1")
        recheck = [f for k, f in self.events if k == "recheck finished"][0]
        self.assertIn(runner.checks.COMMIT, recheck["failed"])

    def test_a_failed_ticket_that_did_not_end_cleanly_stays_failed_though_it_committed(self):
        self.write(self.ticket, "# 01: A\n\n**Status:** built (2026-11-20)\n")
        self.git("commit", "-q", "-am", "Ticket 01")
        fix = {"failed": [runner.checks.CLEAN], "details": {}}
        why = self.r._recheck("run-x", self.plan("FAILED", [runner.checks.CLEAN], fix), runner.checks.CheckOutput())
        self.assertEqual(why, f"01 still fails its checks after its fix session: {runner.checks.CLEAN}")

    def test_a_failed_ticket_that_still_fails_after_its_fix_stays_stopped(self):
        fix = {"failed": [runner.checks.COMMIT], "details": {}}
        why = self.r._recheck("run-x", self.plan("FAILED", fix=fix), runner.checks.CheckOutput())
        self.assertIn("01 still fails its checks after its fix session", why)
        self.assertEqual(self.sessions, [])


if __name__ == "__main__":
    unittest.main()
