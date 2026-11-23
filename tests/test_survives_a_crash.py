import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from unittest import mock

from deck import record, runner, stream

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "out", "test-crash")


def fresh_runs():
    if os.path.exists(OUT):
        shutil.rmtree(OUT)
    os.makedirs(os.path.join(OUT, "r1"))
    return mock.patch.object(record, "RUNS", OUT)


def started(nn="01", **kw):
    return {"t": "2026-11-01T10:00:05+00:00", "event": "ticket started", "ticket": nn, "title": "A",
            "file": f"{nn}-a.md", "status": "ready-for-agent", "head": "aaa", "dirty_before": [], **kw}


def a_run(*more):
    return [{"t": "2026-11-01T10:00:00+00:00", "event": "run started", "tickets": ["01", "03"]},
            {"t": "2026-11-01T10:00:01+00:00", "event": "baseline", "failing": [], "summary": "2 of 2"}, *more]


class TornLine(unittest.TestCase):
    def setUp(self):
        p = fresh_runs()
        p.start()
        self.addCleanup(p.stop)
        self.file = record.path("r1", record.EVENTS)

    def write(self, data):
        with open(self.file, "wb") as f:
            f.write(data)

    def test_a_torn_last_line_is_skipped_recorded_and_the_next_event_reads(self):
        self.write(b'{"t": "a", "event": "run started", "tickets": ["01"]}\n{"t": "b", "event": "tick')
        self.assertEqual(record.mend("r1"), '{"t": "b", "event": "tick')
        record.event("r1", "run carried on", ticket="01")
        kinds = [e["event"] for e in record.read_events("r1")]
        self.assertEqual(kinds, ["run started", "torn line skipped", "run carried on"])
        torn = record.read_events("r1")[1]
        self.assertEqual((torn["text"], torn["bytes"]), ('{"t": "b", "event": "tick', 25))

    def test_a_whole_record_is_left_as_it_is(self):
        self.write(b'{"t": "a", "event": "run started"}\n')
        self.assertIsNone(record.mend("r1"))
        with open(self.file, "rb") as f:
            self.assertEqual(f.read(), b'{"t": "a", "event": "run started"}\n')

    def test_an_event_cut_only_before_its_newline_is_kept(self):
        self.write(b'{"t": "a", "event": "run started"}')
        self.assertIsNone(record.mend("r1"))
        self.assertEqual([e["event"] for e in record.read_events("r1")], ["run started"])

    def test_no_record_is_no_harm(self):
        self.assertIsNone(record.mend("nothing-here"))


class PlanAfterACrash(unittest.TestCase):
    def test_a_session_with_no_end_is_the_one_a_crash_may_have_left_running(self):
        s = {"t": "c", "event": "session started", "ticket": "01", "pid": 42, "created": 7, "stream_from": 0}
        plan = record.carry_plan(a_run(started(), s))
        self.assertEqual((plan["state"], plan["session"]["pid"], plan["session"]["created"]), ("RUNNING", 42, 7))
        ended = record.carry_plan(a_run(started(), s, {"t": "d", "event": "session ended", "ticket": "01", "exit": 0}))
        self.assertIsNone(ended["session"])

    def test_an_adopted_run_is_running_again(self):
        run = record.fold(a_run(started(), {"t": "e", "event": "run stopped", "why": "x"},
                                {"t": "f", "event": "run adopted", "ticket": "01"}))
        self.assertIsNone(run["stopped"])

    def test_the_time_the_program_stopped_is_its_last_event(self):
        self.assertEqual(record.last_time(a_run(started())), "2026-11-01T10:00:05+00:00")
        mended = a_run(started(), {"t": "2026-11-01T12:00:00+00:00", "event": "torn line skipped", "text": "{"})
        self.assertEqual(record.last_time(mended), "2026-11-01T10:00:05+00:00")  # not the restart's time
        self.assertIsNone(record.last_time([]))


class TailRead(unittest.TestCase):
    def test_lines_from_an_offset_a_half_line_waits_for_its_end(self):
        os.makedirs(OUT, exist_ok=True)
        path = os.path.join(OUT, "tail.jsonl")
        with open(path, "wb") as f:
            f.write(b"old line\nfirst\nsec")
        tail = stream.Tail(path, offset=len(b"old line\n"))
        self.assertEqual(tail.lines(), ["first"])
        with open(path, "ab") as f:
            f.write(b"ond\r\nthird")
        self.assertEqual(tail.lines(), ["second"])
        self.assertEqual(tail.lines(final=True), ["third"])
        self.assertEqual(tail.lines(final=True), [])

    def test_a_missing_file_has_no_lines(self):
        self.assertEqual(stream.Tail(os.path.join(OUT, "none.jsonl")).lines(final=True), [])


@unittest.skipUnless(sys.platform == "win32", "Windows processes")
class Adopting(unittest.TestCase):
    def test_the_process_the_record_names_is_adopted_and_its_exit_code_read(self):
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1); raise SystemExit(3)"])
        when = runner.created(p.pid)
        self.assertIsNotNone(when)
        self.assertIsNone(runner.adopt(p.pid, when + 1))  # another process given the same number
        a = runner.adopt(p.pid, when)
        self.assertIsNotNone(a)
        self.assertIsNone(a.poll())
        self.assertEqual(a.wait(), 3)
        p.wait()
        self.assertIsNone(runner.adopt(p.pid, when))  # ended
        self.assertFalse(runner.alive(p.pid, when))

    def test_no_pid_is_nothing_to_adopt(self):
        self.assertIsNone(runner.adopt(None))
        self.assertFalse(runner.alive(None))


# A stand-in for `claude -p`: writes a session id, waits, then its final reply, to its own stdout.
FAKE = ("import json, sys, time\n"
        "print(json.dumps({'type': 'system', 'session_id': 's-9'}), flush=True)\n"
        "time.sleep(float(sys.argv[1]))\n"
        "print(json.dumps({'type': 'result', 'result': 'done', 'is_error': False, 'session_id': 's-9'}), flush=True)\n")


@unittest.skipUnless(sys.platform == "win32", "Windows processes")
class ASessionOutlivesTheProgram(unittest.TestCase):
    """One program starts a session and dies; the next adopts it from the record and reads its end."""

    def setUp(self):
        p = fresh_runs()
        p.start()
        self.addCleanup(p.stop)
        self.events = []
        e = mock.patch.object(runner.record, "event", lambda run, kind, **f: self.events.append((kind, f)))
        e.start()
        self.addCleanup(e.stop)
        self.ws = {"name": "w", "repo": OUT}
        with open(record.path("r1", "01-session.jsonl"), "wb") as f:
            f.write(b'{"type": "result", "result": "an earlier session"}\n')

    def test_a_session_started_detached_is_read_from_its_own_stream_by_the_next_program(self):
        first = runner.Runner(self.ws)
        p, started = first._start("r1", "01", [sys.executable, "-c", FAKE, "1.5"], "go")
        self.assertGreater(started["stream_from"], 0)  # after the earlier session's lines
        self.assertEqual(started["created"], runner.created(p.pid))
        del first  # the program that started it is gone; nothing reads its stream now

        a = runner.adopt(started["pid"], started["created"])
        exit_code, s, too_long = runner.Runner(self.ws)._watch("r1", "01", a, started)
        self.assertEqual((exit_code, s.reply, s.session_id, too_long), (0, "done", "s-9", False))
        self.assertIn(("session id", {"ticket": "01", "session_id": "s-9"}), self.events)
        p.wait()

    def test_a_session_id_already_recorded_is_not_recorded_again(self):
        r = runner.Runner(self.ws)
        p, started = r._start("r1", "01", [sys.executable, "-c", FAKE, "0"], "go")
        r._watch("r1", "01", p, started, known_id="s-9")
        self.assertNotIn("session id", [k for k, f in self.events])


class Recover(unittest.TestCase):
    """On start the program adopts the session its latest run left running, or leaves the run stopped."""

    def setUp(self):
        self.r = runner.Runner({"name": "w"})
        self.adopted = []
        self.r._adopt = lambda run, plan, proc: self.adopted.append((run, plan["ticket"], proc))
        for name, value in (("latest_run", "r1"), ("mend", None)):
            p = mock.patch.object(runner.record, name, return_value=value)
            p.start()
            self.addCleanup(p.stop)

    def recover(self, events, proc):
        with mock.patch.object(runner.record, "read_events", return_value=events), \
                mock.patch.object(runner, "adopt", return_value=proc) as adopt, \
                mock.patch.object(runner.threading, "Thread") as thread:
            got = self.r.recover()
            if thread.called:
                kw = thread.call_args.kwargs
                kw["target"](*kw["args"])
            return got, adopt

    def test_a_session_still_running_is_adopted_and_the_run_is_this_programs_again(self):
        s = {"t": "c", "event": "session started", "ticket": "01", "pid": 42, "created": 7, "stream_from": 0}
        got, adopt = self.recover(a_run(started(), s), proc := mock.Mock(pid=42))
        adopt.assert_called_once_with(42, 7)
        self.assertEqual(got, "r1")
        self.assertEqual(self.adopted, [("r1", "01", proc)])
        self.assertEqual((self.r.run, self.r.waiting), ("r1", {"03"}))

    def test_a_session_that_ended_with_the_program_leaves_the_run_stopped(self):
        s = {"t": "c", "event": "session started", "ticket": "01", "pid": 42, "created": 7, "stream_from": 0}
        got, _ = self.recover(a_run(started(), s), None)
        self.assertIsNone(got)
        self.assertIsNone(self.r.run)
        self.assertEqual(self.adopted, [])

    def test_a_run_that_stopped_or_finished_adopts_nothing(self):
        s = {"t": "c", "event": "session started", "ticket": "01", "pid": 42, "stream_from": 0}
        for end in ({"t": "d", "event": "run finished"},
                    {"t": "d", "event": "ticket stopped", "ticket": "01", "why": "Stop clicked"}):
            got, adopt = self.recover(a_run(started(), s, end), mock.Mock(pid=42))
            self.assertIsNone(got)
        self.assertEqual(self.adopted, [])


@unittest.skipUnless(sys.platform == "win32", "Windows processes")
class AdoptedTicketIsChecked(unittest.TestCase):
    """An adopted session's ticket goes through the checks as usual, and its time counts from its start."""

    def test_the_adopted_session_is_watched_then_checked(self):
        r = runner.Runner({"name": "w", "repo": OUT, "tickets": "t"})
        calls = []
        r._watch = lambda run, nn, p, sess, known_id=None, fix=False: calls.append(("watch", sess["pid"], known_id)) or (
            0, stream.Stream(session_id="s-1", reply="ok"), False)
        r._checks = lambda *a, **k: calls.append(("checks", k["session"][0])) or []
        r._session = lambda *a, **k: self.fail("an adopted ticket starts no session")
        ev = []
        plan = {"started": started(), "session_id": "s-1", "seconds": 0,
                "session": {"pid": 42, "t": "2026-11-01T10:00:06+00:00", "stream_from": 0}}
        with mock.patch.object(runner.record, "event", lambda run, kind, **f: ev.append((kind, f))), \
                mock.patch.object(runner.record, "write_text"), \
                mock.patch.object(runner.tickets, "read_ticket", return_value=mock.Mock(status="built (x)")):
            state, why = r._ticket("r1", runner.tickets.Ticket("01", "01-a.md", "A", "ready-for-agent"),
                                   runner.checks.CheckOutput(), {"review": True, "clicks": True},
                                   carry=plan, adopted=mock.Mock(pid=42))
        self.assertEqual(calls, [("watch", 42, "s-1"), ("checks", 0)])
        self.assertEqual((state, why), ("BUILT", None))
        self.assertNotIn("ticket started", [k for k, f in ev])
        finished = [f for k, f in ev if k == "ticket finished"][0]
        self.assertGreater(finished["seconds"], 3600)  # from 10:00:05 on 2026-11-01, not from the restart


if __name__ == "__main__":
    unittest.main()
