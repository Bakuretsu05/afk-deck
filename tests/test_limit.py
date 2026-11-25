"""A usage limit read from a session's stream, and the wait that carries the session on (made-up samples)."""
import json
import os
import tempfile
import threading
import time
import unittest
from unittest import mock

from deck import account, runner, stream


def line(obj):
    return json.dumps(obj)


INIT = line({"type": "system", "subtype": "init", "session_id": "sess-1"})


def rate(status, resets, five=0.5, seven=0.4):
    return line({"type": "rate_limit_event", "rate_limit_info": {
        "status": status, "resetsAt": resets, "rateLimitType": "five_hour",
        "unifiedWindows": {"five_hour": {"utilization": five, "resetsAt": resets},
                           "seven_day": {"utilization": seven, "resetsAt": resets + 7000}}}})


LIMIT = line({"type": "result", "subtype": "success", "is_error": True, "api_error_status": 429,
              "result": "You've hit your session limit · resets 5:40am (Europe/Somewhere)"})
LATER = line({"type": "result", "subtype": "success", "is_error": False, "result": "a later line"})


class LimitInTheStream(unittest.TestCase):
    def test_a_limit_in_a_middle_result_line_is_found(self):
        s = stream.read_stream([INIT, rate("allowed", 1000), LIMIT, LATER])
        self.assertIn("hit your session limit", s.limit)
        self.assertEqual(s.reply, "a later line")  # the reply is still the last result line

    def test_the_message_alone_counts_on_an_error_result(self):
        msg = line({"type": "result", "is_error": True, "result": "You've hit your weekly limit"})
        self.assertEqual(stream.read_stream([INIT, msg]).limit, "You've hit your weekly limit")

    def test_status_429_alone_counts(self):
        msg = line({"type": "result", "is_error": True, "api_error_status": 429, "result": "rate limited"})
        self.assertEqual(stream.read_stream([INIT, msg]).limit, "rate limited")

    def test_a_finished_reply_that_mentions_a_limit_is_not_one(self):
        msg = line({"type": "result", "is_error": False, "result": "Built: it now sees 'hit your ... limit'."})
        self.assertIsNone(stream.read_stream([INIT, msg]).limit)

    def test_the_reset_is_read_from_the_rejected_events_resets_at(self):
        s = stream.read_stream([INIT, rate("allowed", 1000), rate("rejected", 2000, five=1), LIMIT])
        self.assertEqual(s.resets, 2000)

    def test_an_allowed_event_with_a_full_window_names_that_windows_reset(self):
        s = stream.read_stream([INIT, line({"type": "rate_limit_event", "rate_limit_info": {
            "status": "allowed_warning", "unifiedWindows": {
                "five_hour": {"utilization": 0.3, "resetsAt": 500},
                "seven_day": {"utilization": 1, "resetsAt": 9000}}}}), LIMIT])
        self.assertEqual(s.resets, 9000)

    def test_no_limit_event_leaves_the_reset_unknown(self):
        self.assertIsNone(stream.read_stream([INIT, rate("allowed", 1000), LIMIT]).resets)


class WaitUntil(unittest.TestCase):
    def test_the_wait_ends_three_minutes_after_the_reset(self):
        self.assertEqual(runner.limit_until(10_000, now=5_000), 10_180)

    def test_an_unknown_reset_waits_half_an_hour(self):
        self.assertEqual(runner.limit_until(None, now=5_000), 5_000 + 1800)

    def test_a_reset_already_past_still_waits_a_minute(self):
        self.assertEqual(runner.limit_until(1_000, now=5_000), 5_060)


class LoginStamp(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        self.json, self.cred = os.path.join(d, ".claude.json"), os.path.join(d, ".credentials.json")
        self.write("a@example.invalid")
        with open(self.cred, "w") as f:
            f.write("{}")
        self.login = account.Login(self.json, self.cred)

    def write(self, email):
        with open(self.json, "w", encoding="utf-8") as f:
            json.dump({"oauthAccount": {"emailAddress": email}, "pad": email * 3}, f)

    def test_another_account_changes_the_stamp(self):
        before = self.login.stamp()
        self.write("bb@example.invalid")
        self.assertNotEqual(self.login.stamp(), before)

    def test_a_new_login_to_the_same_account_changes_the_stamp(self):
        before = self.login.stamp()
        t = os.stat(self.cred).st_mtime_ns + 5_000_000_000
        os.utime(self.cred, ns=(t, t))
        self.assertNotEqual(self.login.stamp(), before)

    def test_a_file_written_with_a_byte_order_mark_is_read(self):
        with open(self.json, "w", encoding="utf-8-sig") as f:
            json.dump({"oauthAccount": {"emailAddress": "c@example.invalid"}}, f)
        self.assertEqual(self.login.stamp()[0], "c@example.invalid")

    def test_nothing_changed_keeps_the_stamp(self):
        self.assertEqual(self.login.stamp(), self.login.stamp())


class CarryOn(unittest.TestCase):
    """The ticket's sessions with a made-up `_session`: a limit waits, then carries on with --resume."""

    def setUp(self):
        self.events = []
        p = mock.patch.object(runner.record, "event", lambda run, kind, **f: self.events.append((kind, f)))
        p.start()
        self.addCleanup(p.stop)
        w = mock.patch.object(runner.record, "write_text")
        w.start()
        self.addCleanup(w.stop)
        q = mock.patch.object(runner.notice, "send")
        self.notice = q.start()
        self.addCleanup(q.stop)
        self.r = runner.Runner({"name": "w", "tickets": "tickets", "rules": "R"})
        self.r.login = mock.Mock()
        self.r.login.current.return_value = "a@example.invalid"
        self.stamps = [("a@example.invalid", 1)]
        self.r.login.stamp.side_effect = lambda: self.stamps[-1]
        self.calls = []

    def sessions(self, outcomes):
        """`_session` replaced: each call takes the next outcome, 'limit' or 'done'."""
        def fake(run, ticket, text, resume=None, n=1, budget=None, **kw):
            self.calls.append((text, resume))
            s = stream.Stream(session_id="sess-1")
            if outcomes.pop(0) == "limit":
                s.limit, s.resets, s.is_error, s.reply = "You've hit your session limit", int(time.time()) + 3600, True, "limit"
            else:
                s.reply = "done"
            return 0, s, False
        self.r._session = fake

    def ticket(self):
        from deck.tickets import Ticket
        return Ticket("07", "07-x.md", title="X")

    def test_a_new_login_carries_the_same_session_on_with_the_carry_on_prompt(self):
        self.sessions(["limit", "done"])
        with mock.patch.object(runner, "LOGIN_CHECK_SECONDS", 0.01):
            t = threading.Timer(0.1, lambda: self.stamps.append(("b@example.invalid", 2)))
            t.start()
            _, s, _, stopped = self.r._sessions("run-x", self.ticket(), "the prompt")
        self.assertIsNone(stopped)
        self.assertEqual(s.reply, "done")
        self.assertEqual(self.calls[0], ("the prompt", None))
        self.assertEqual(self.calls[1], (runner.carry_on_prompt(self.r.ws, self.ticket(), "a usage limit"), "sess-1"))
        kinds = [k for k, _ in self.events]
        self.assertIn("limit", kinds)
        limit = dict(self.events)["limit"]
        self.assertEqual(limit["account"], "a@example.invalid")
        self.assertEqual(dict(self.events)["limit over"]["why"], "the login changed")
        self.notice.assert_called_once()
        self.assertEqual(self.notice.call_args[0][1], "limit")

    def test_the_carry_on_prompt_is_worded_as_the_design_gives_it(self):
        self.assertEqual(runner.carry_on_prompt(self.r.ws, self.ticket(), "a usage limit"),
                         "You were stopped partway through `tickets\\07-x.md` (a usage limit). "
                         "Carry on from where you stopped, under the same rules.")

    def test_the_reset_passing_carries_it_on(self):
        self.sessions(["limit", "done"])
        with mock.patch.object(runner, "LOGIN_CHECK_SECONDS", 0.01), \
                mock.patch.object(runner, "limit_until", lambda resets, now=None: time.time() + 0.05):
            _, s, _, stopped = self.r._sessions("run-x", self.ticket(), "p")
        self.assertIsNone(stopped)
        self.assertEqual(dict(self.events)["limit over"]["why"], "the reset passed")

    def test_thirty_carry_ons_stop_the_run(self):
        self.sessions(["limit"] * 31)
        with mock.patch.object(runner, "limit_until", lambda resets, now=None: 0):
            _, s, _, stopped = self.r._sessions("run-x", self.ticket(), "p")
        self.assertEqual(len(self.calls), 31)  # the first session and 30 carry-ons
        self.assertEqual(stopped, ("Interrupted too often", "07 was interrupted too often (30 carry-ons)"))

    def test_stop_during_a_limit_wait_ends_the_wait_and_carries_nothing_on(self):
        self.sessions(["limit", "done"])
        with mock.patch.object(runner, "LOGIN_CHECK_SECONDS", 0.01):
            t = threading.Timer(0.1, lambda: setattr(self.r, "stopping", True))
            t.start()
            began = time.monotonic()
            _, s, _, stopped = self.r._sessions("run-x", self.ticket(), "p")
        self.assertLess(time.monotonic() - began, 5)  # not the hour to the reset
        self.assertIsNone(stopped)  # the ticket's own Stop handling records it STOPPED
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(dict(self.events)["limit over"]["why"], runner.STOP_WHY)
        self.assertNotIn("session carried on", [k for k, _ in self.events])

    def test_ran_too_long_counts_the_tickets_sessions_together(self):
        budgets, outcomes = [], ["limit", "done"]

        def fake(run, ticket, text, resume=None, n=1, budget=None, **kw):
            budgets.append(budget)
            time.sleep(0.05)
            s = stream.Stream(session_id="sess-1")
            if outcomes.pop(0) == "limit":
                s.limit, s.is_error = "You've hit your session limit", True
            return 0, s, False
        self.r._session = fake
        with mock.patch.object(runner, "TOO_LONG", 10), \
                mock.patch.object(runner, "limit_until", lambda resets, now=None: 0):
            self.r._sessions("run-x", self.ticket(), "p")
        self.assertEqual(budgets[0], 10)
        self.assertLess(budgets[1], 9.96)

    def test_a_token_refreshed_during_the_session_is_not_a_new_login(self):
        self.sessions(["limit", "done"])
        self.stamps.append(("a@example.invalid", 2))  # rewritten before the limit, then unchanged
        with mock.patch.object(runner, "LOGIN_CHECK_SECONDS", 0.01), \
                mock.patch.object(runner, "limit_until", lambda resets, now=None: time.time() + 0.1):
            self.r._sessions("run-x", self.ticket(), "p")
        self.assertEqual(dict(self.events)["limit over"]["why"], "the reset passed")

    def test_a_limit_with_no_session_id_stops_the_run(self):
        def fake(run, ticket, text, resume=None, n=1, budget=None, **kw):
            return 1, stream.Stream(limit="You've hit your limit", is_error=True), False
        self.r._session = fake
        _, s, _, stopped = self.r._sessions("run-x", self.ticket(), "p")
        self.assertIn("no session id", stopped[1])


class FoldLimit(unittest.TestCase):
    def events(self, *more):
        from deck import record
        base = [{"t": "T0", "event": "run started", "tickets": ["07"]},
                {"t": "T1", "event": "ticket started", "ticket": "07", "title": "X"},
                {"t": "T1", "event": "session started", "ticket": "07"},
                {"t": "T2", "event": "limit", "ticket": "07", "account": "a", "resets": 100, "until": 280}]
        return record.fold(base + list(more))["tickets"]["07"]

    def test_a_limit_shows_limit_with_its_account_and_reset(self):
        t = self.events()
        self.assertEqual(t["state"], "LIMIT")
        self.assertEqual((t["limit"]["account"], t["limit"]["resets"], t["limit"]["until"]), ("a", 100, 280))

    def test_carrying_on_runs_again_in_a_second_session(self):
        t = self.events({"t": "T3", "event": "session carried on", "ticket": "07", "carry_on": 1},
                        {"t": "T3", "event": "session started", "ticket": "07"})
        self.assertEqual((t["state"], t["limit"], t["sessions"], t["carry_ons"]), ("RUNNING", None, 2, 1))


if __name__ == "__main__":
    unittest.main()
