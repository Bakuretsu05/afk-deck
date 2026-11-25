"""A lost connection or a refused login read from a session (made-up samples), and the waits that carry the
session on; then a stub `claude` that fails offline once, on a made-up workspace, carried on to built."""
import itertools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

from deck import record, runner, stream
from deck.tickets import Ticket

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def result(text, is_error=True, status=None):
    obj = {"type": "result", "subtype": "success", "is_error": is_error, "result": text}
    if status:
        obj["api_error_status"] = status
    return json.dumps(obj)


INIT = json.dumps({"type": "system", "subtype": "init", "session_id": "sess-1"})
CLOUDFLARE = ("API Error: 403 <!DOCTYPE html><title>Attention Required! | Cloudflare</title>"
              "<h1>Sorry, you have been blocked</h1>")


class ReadTheStream(unittest.TestCase):
    def read(self, *lines):
        return stream.read_stream([INIT, *lines])

    def test_a_cloudflare_403_page_is_the_network_never_the_login(self):
        s = self.read(result(CLOUDFLARE, status=403))
        self.assertIn("Cloudflare", s.offline)
        self.assertIsNone(s.login)

    def test_a_401_is_the_login(self):
        s = self.read(result("API Error: 401 {\"type\":\"error\",\"error\":{\"type\":\"authentication_error\"}}",
                             status=401))
        self.assertIsNotNone(s.login)
        self.assertIsNone(s.offline)

    def test_a_login_message_alone_is_the_login(self):
        self.assertEqual(self.read(result("Invalid API key · Please run /login")).login,
                         "Invalid API key · Please run /login")

    def test_a_finished_reply_that_mentions_a_login_in_passing_is_neither(self):
        s = self.read(result("Built: a 401 now waits for /login (Please run /login), ECONNRESET retries.",
                             is_error=False))
        self.assertIsNone(s.login)
        self.assertIsNone(s.offline)

    def test_each_listed_network_error_is_the_network(self):
        for text in ("API Error: Can't reach the API", "getaddrinfo ENOTFOUND api.anthropic.com",
                     "read ECONNRESET", "connect ETIMEDOUT", "getaddrinfo EAI_AGAIN api.anthropic.com",
                     "API Error: 529 {\"type\":\"overloaded_error\",\"message\":\"Overloaded\"}",
                     "API Error: Connection error."):
            with self.subTest(text=text):
                self.assertEqual(self.read(result(text)).offline, text)

    def test_a_lost_connection_in_a_middle_result_line_is_found(self):
        s = self.read(result("read ECONNRESET"), result("Execution stopped"))
        self.assertEqual(s.offline, "read ECONNRESET")
        self.assertEqual(stream.interrupted(s, clean=False), "offline")

    def test_a_session_that_ended_clean_got_past_a_passing_error(self):
        s = self.read(result("read ECONNRESET"), result("Built.", is_error=False))
        self.assertIsNone(stream.interrupted(s, clean=True))
        s.limit = "hit your limit"  # a limit still counts: its message is not always the last line
        self.assertEqual(stream.interrupted(s, clean=True), "limit")

    def test_stderr_of_a_failed_session_names_the_login(self):
        s = self.read()
        stream.read_error_text(s, "Error: Invalid API key · Please run /login\n")
        self.assertIn("/login", s.login)

    def test_stderr_with_a_cloudflare_page_is_the_network(self):
        s = self.read()
        stream.read_error_text(s, "Error: 403 Attention Required! | Cloudflare\n")
        self.assertIsNotNone(s.offline)
        self.assertIsNone(s.login)

    def test_what_interrupted_puts_a_limit_first_then_the_login_then_the_network(self):
        s = stream.Stream(limit="hit your limit", login="Please run /login", offline="ECONNRESET")
        self.assertEqual(stream.interrupted(s), "limit")
        s.limit = None
        self.assertEqual(stream.interrupted(s), "login")
        s.login = None
        self.assertEqual(stream.interrupted(s), "offline")
        s.offline = None
        self.assertIsNone(stream.interrupted(s))


class Waits(unittest.TestCase):
    """The ticket's sessions with a made-up `_session`: each interruption waits, then carries on."""

    def setUp(self):
        self.events = []
        for name, fn in (("event", lambda run, kind, **f: self.events.append((kind, f))),
                         ("write_text", lambda *a: None)):
            p = mock.patch.object(runner.record, name, fn)
            p.start()
            self.addCleanup(p.stop)
        q = mock.patch.object(runner.notice, "send")
        q.start()
        self.addCleanup(q.stop)
        self.r = runner.Runner({"name": "w", "tickets": "tickets", "rules": "R"})
        self.r.login = mock.Mock()
        self.r.login.current.return_value = "a@example.invalid"
        self.stamps = [("a@example.invalid", 1)]
        self.r.login.stamp.side_effect = lambda: self.stamps[-1]
        self.calls = []

    def sessions(self, outcomes, session_id="sess-1"):
        def fake(run, ticket, text, resume=None, n=1, budget=None, **kw):
            self.calls.append((text, resume))
            s = stream.Stream(session_id=session_id)
            what = outcomes.pop(0)
            if what == "offline":
                s.offline, s.is_error, s.reply = "read ECONNRESET", True, "read ECONNRESET"
            elif what == "login":
                s.login, s.is_error, s.reply = "Please run /login", True, "Please run /login"
            else:
                s.reply = "done"
            return 0, s, False
        self.r._session = fake

    def ticket(self):
        return Ticket("08", "08-x.md", title="X")

    def login_later(self, email, n):
        """A new login 0.1 s from now, the timer cancelled when the test ends."""
        t = threading.Timer(0.1, lambda: self.stamps.append((email, n)))
        t.start()
        self.addCleanup(t.cancel)

    def test_a_passing_error_in_a_clean_session_does_not_wait(self):
        def fake(run, ticket, text, resume=None, n=1, budget=None, **kw):
            self.calls.append(text)
            return 0, stream.Stream(session_id="sess-1", offline="read ECONNRESET", reply="Built."), False
        self.r._session = fake
        _, s, _, stopped = self.r._sessions("run-x", self.ticket(), "p")
        self.assertIsNone(stopped)
        self.assertEqual(len(self.calls), 1)

    def kinds(self):
        return [k for k, _ in self.events]

    def test_a_lost_connection_tries_again_on_the_same_session(self):
        self.sessions(["offline", "done"])
        with mock.patch.object(runner, "OFFLINE_RETRY", 0.05):
            _, s, _, stopped = self.r._sessions("run-x", self.ticket(), "the prompt")
        self.assertIsNone(stopped)
        self.assertEqual(s.reply, "done")
        self.assertEqual(self.calls[1], (runner.carry_on_prompt(self.r.ws, self.ticket(), "a lost connection"),
                                         "sess-1"))
        events = dict(self.events)
        self.assertEqual(events["no connection"]["text"], "read ECONNRESET")
        self.assertGreaterEqual(events["no connection over"]["seconds"], 0)
        self.assertNotIn("limit", self.kinds())

    def test_no_connection_for_three_hours_stops_the_run(self):
        self.sessions(["offline"] * 5)
        clock = itertools.count(0, 3600)  # each look at the time is an hour later
        with mock.patch.object(runner, "OFFLINE_RETRY", 1), \
                mock.patch.object(runner.time, "time", lambda: next(clock)):
            _, s, _, stopped = self.r._sessions("run-x", self.ticket(), "p")
        self.assertEqual(stopped[0], "No connection")
        self.assertIn("no connection for 3 hours", stopped[1])

    def test_a_session_that_worked_a_while_restarts_the_three_hours(self):
        clock = itertools.count(0, 3600)
        outcomes = ["offline"] * 4 + ["done"]

        def fake(run, ticket, text, resume=None, n=1, budget=None, **kw):
            self.calls.append(text)
            time.sleep(0.02)  # each session works longer than a retry: its connection came back
            s = stream.Stream(session_id="sess-1")
            if outcomes.pop(0) == "offline":
                s.offline, s.is_error = "read ECONNRESET", True
            return 0, s, False
        self.r._session = fake
        with mock.patch.object(runner, "OFFLINE_RETRY", 0.01), \
                mock.patch.object(runner.time, "time", lambda: next(clock)):
            _, s, _, stopped = self.r._sessions("run-x", self.ticket(), "p")
        self.assertIsNone(stopped)
        self.assertEqual(len(self.calls), 5)

    def test_a_refused_login_waits_for_a_new_login_then_carries_on(self):
        self.sessions(["login", "done"])
        with mock.patch.object(runner, "LOGIN_WAIT_CHECK", 0.01):
            self.login_later("a@example.invalid", 2)
            _, s, _, stopped = self.r._sessions("run-x", self.ticket(), "p")
        self.assertIsNone(stopped)
        self.assertEqual(self.calls[1][1], "sess-1")
        self.assertIn("a refused login", self.calls[1][0])
        events = dict(self.events)
        self.assertEqual(events["login refused"]["account"], "a@example.invalid")
        self.assertIn("seconds", events["login over"])

    def test_no_new_login_in_twelve_hours_stops_the_run(self):
        self.sessions(["login"])
        with mock.patch.object(runner, "LOGIN_WAIT_CHECK", 0.01), mock.patch.object(runner, "LOGIN_WAIT", 0.05):
            _, s, _, stopped = self.r._sessions("run-x", self.ticket(), "p")
        self.assertEqual(stopped[0], "Login refused")
        self.assertIn("no new login", stopped[1])

    def test_a_refused_login_with_no_session_id_starts_the_ticket_afresh(self):
        self.sessions(["login", "done"], session_id=None)
        with mock.patch.object(runner, "LOGIN_WAIT_CHECK", 0.01):
            self.login_later("b@example.invalid", 2)
            _, s, _, stopped = self.r._sessions("run-x", self.ticket(), "the prompt")
        self.assertIsNone(stopped)
        self.assertEqual(self.calls[1], ("the prompt", None))


class FoldWaits(unittest.TestCase):
    def fold(self, *more):
        base = [{"t": "T0", "event": "run started", "tickets": ["08"]},
                {"t": "T1", "event": "ticket started", "ticket": "08", "title": "X"},
                {"t": "T1", "event": "session started", "ticket": "08"}]
        return record.fold(base + list(more))["tickets"]["08"]

    def test_no_connection_shows_its_wait_and_then_its_cost(self):
        t = self.fold({"t": "T2", "event": "no connection", "ticket": "08", "text": "ECONNRESET", "until": 99})
        self.assertEqual((t["state"], t["limit"]["what"], t["limit"]["until"]), ("LIMIT", "offline", 99))
        t = self.fold({"t": "T2", "event": "no connection", "ticket": "08", "text": "ECONNRESET", "until": 99},
                      {"t": "T3", "event": "no connection over", "ticket": "08", "seconds": 600},
                      {"t": "T3", "event": "session carried on", "ticket": "08", "carry_on": 1})
        self.assertEqual((t["state"], t["waits"]), ("RUNNING", [{"what": "offline", "seconds": 600}]))

    def test_a_refused_login_shows_its_account(self):
        t = self.fold({"t": "T2", "event": "login refused", "ticket": "08", "account": "a", "until": 99})
        self.assertEqual((t["state"], t["limit"]["what"], t["limit"]["account"]), ("LIMIT", "login", "a"))

    def test_a_limit_wait_is_counted_too(self):
        t = self.fold({"t": "T2", "event": "limit", "ticket": "08", "account": "a", "until": 9},
                      {"t": "T3", "event": "limit over", "ticket": "08", "why": "the reset passed", "seconds": 60})
        self.assertEqual(t["waits"], [{"what": "limit", "seconds": 60}])


class StubOffline(unittest.TestCase):
    """A stub `claude` that loses its connection once (a Cloudflare page), then builds: the ticket carries
    on and passes its checks."""

    def setUp(self):
        base = os.path.join(ROOT, "out")
        os.makedirs(base, exist_ok=True)
        self.dir = tempfile.mkdtemp(prefix="t-offline-", dir=base)
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        repo = os.path.join(self.dir, "ws")
        os.makedirs(os.path.join(repo, "tickets"))
        with open(os.path.join(repo, "tickets", "01-a.md"), "w", encoding="utf-8", newline="\n") as f:
            f.write("# 01: A\n\n**Status:** ready-for-agent\n**Blocked by:** none\n\n## Comments\n")
        with open(os.path.join(repo, "check.py"), "w", encoding="utf-8") as f:
            f.write('print("1 of 1 samples answer")\n')
        for args in (["init", "-q", "-b", "main"], ["config", "user.name", "t"],
                     ["config", "user.email", "t@example.invalid"], ["add", "."], ["commit", "-q", "-m", "s"]):
            subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True)
        runs = os.path.join(self.dir, "runs")
        os.makedirs(os.path.join(runs, "r"))
        p = mock.patch.object(record, "RUNS", runs)
        p.start()
        self.addCleanup(p.stop)
        q = mock.patch.object(runner.notice, "send")
        q.start()
        self.addCleanup(q.stop)
        self.ws = {"name": "t", "repo": repo, "tickets": "tickets", "rules": "R",
                   "claude": [sys.executable, "-B", os.path.join(ROOT, "tests", "stub_claude.py"), "--offline"],
                   "check": {"command": [sys.executable, "-B", "check.py"], "failing": r"^Row (\d+),",
                             "summary": "samples answer"}}

    def test_the_ticket_carries_on_and_builds(self):
        r = runner.Runner(self.ws)
        base = runner.checks.read(self.ws, runner.checks.run_check(self.ws))
        with mock.patch.object(runner, "OFFLINE_RETRY", 0.1):
            state, why = r._ticket("r", Ticket("01", "01-a.md", title="A", status="ready-for-agent"), base,
                                   {"review": True, "clicks": True})
        self.assertEqual((state, why), ("BUILT", None))
        kinds = [e["event"] for e in record.read_events("r")]
        self.assertIn("no connection", kinds)
        self.assertEqual(kinds.count("session started"), 2)
        carried = [e for e in record.read_events("r") if e["event"] == "session started"][1]
        self.assertEqual(carried["resume"], "stub-session-1")


if __name__ == "__main__":
    unittest.main()
