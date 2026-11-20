import json
import os
import shutil
import tempfile
import time
import unittest
from unittest import mock

from deck import account, record, stream

# A made-up rate_limit_event, shaped as a session's stream-json writes one.
EVENT = {"type": "rate_limit_event", "session_id": "s-1",
         "rate_limit_info": {"status": "allowed", "resetsAt": 1800000000, "rateLimitType": "five_hour",
                             "unifiedWindows": {"five_hour": {"utilization": 0.27, "resetsAt": 1800000000},
                                                "seven_day": {"utilization": 0.581, "resetsAt": 1800400000}}}}


class Usage(unittest.TestCase):
    def test_percent_and_reset_time_of_each_window(self):
        self.assertEqual(account.usage(EVENT), {"five_hour": {"percent": 27, "resets": 1800000000},
                                                "seven_day": {"percent": 58, "resets": 1800400000}})

    def test_a_full_window_is_100_or_more(self):
        e = json.loads(json.dumps(EVENT))
        e["rate_limit_info"]["unifiedWindows"]["five_hour"]["utilization"] = 1.0
        self.assertEqual(account.usage(e)["five_hour"]["percent"], 100)

    def test_almost_full_is_not_100(self):
        e = json.loads(json.dumps(EVENT))
        windows = e["rate_limit_info"]["unifiedWindows"]
        windows["five_hour"]["utilization"], windows["seven_day"]["utilization"] = 0.996, 0.29
        u = account.usage(e)
        self.assertEqual((u["five_hour"]["percent"], u["seven_day"]["percent"]), (99, 29))

    def test_a_missing_window_is_none(self):
        e = json.loads(json.dumps(EVENT))
        del e["rate_limit_info"]["unifiedWindows"]["seven_day"]
        self.assertIsNone(account.usage(e)["seven_day"])

    def test_other_lines_are_not_usage(self):
        self.assertIsNone(account.usage({"type": "result", "result": "done"}))
        self.assertIsNone(account.usage({"type": "rate_limit_event"}))
        self.assertIsNone(account.usage({"type": "rate_limit_event", "rate_limit_info": {"unifiedWindows": "x"}}))

    def test_the_stream_keeps_the_latest_usage(self):
        later = json.loads(json.dumps(EVENT))
        later["rate_limit_info"]["unifiedWindows"]["five_hour"]["utilization"] = 0.31
        s = stream.read_stream([json.dumps(EVENT), json.dumps({"type": "assistant"}), json.dumps(later)])
        self.assertEqual(s.usage["five_hour"]["percent"], 31)


class Login(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.file = os.path.join(self.dir, ".claude.json")

    def write(self, email, when):
        with open(self.file, "w", encoding="utf-8") as f:
            json.dump({"projects": {}, "oauthAccount": {"emailAddress": email, "displayName": "x"}}, f)
        os.utime(self.file, (when, when))

    def test_the_account_is_the_email_address(self):
        self.write("a@example.com", time.time())
        self.assertEqual(account.Login(self.file).current(), "a@example.com")

    def test_no_file_or_no_login_is_none(self):
        self.assertIsNone(account.Login(self.file).current())
        with open(self.file, "w", encoding="utf-8") as f:
            f.write("{}")
        self.assertIsNone(account.Login(self.file).current())

    def test_it_follows_a_new_login(self):
        login = account.Login(self.file)
        self.write("a@example.com", 1000)
        self.assertEqual(login.current(), "a@example.com")
        self.write("b@example.com", 2000)
        self.assertEqual(login.current(), "b@example.com")

    def test_a_half_written_file_keeps_the_last_account(self):
        login = account.Login(self.file)
        self.write("a@example.com", 1000)
        login.current()
        with open(self.file, "w", encoding="utf-8") as f:
            f.write('{"oauthAccount": {"emailAdd')
        self.assertEqual(login.current(), "a@example.com")


class LastUsage(unittest.TestCase):
    """The header's numbers survive a restart: the last usage event of the newest run that has one."""

    def setUp(self):
        self.runs = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.runs)
        patcher = mock.patch.object(record, "RUNS", self.runs)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_with(self, name, events, when):
        os.makedirs(os.path.join(self.runs, name))
        p = os.path.join(self.runs, name, record.EVENTS)
        with open(p, "w", encoding="utf-8") as f:
            f.writelines(json.dumps(e) + "\n" for e in events)
        os.utime(p, (when, when))

    def test_no_runs_no_usage(self):
        self.assertIsNone(record.last_usage())

    def test_the_newest_run_with_usage_wins(self):
        u1 = {"five_hour": {"percent": 10, "resets": 1}, "seven_day": None}
        u2 = {"five_hour": {"percent": 40, "resets": 2}, "seven_day": None}
        self.run_with("old", [{"t": "T1", "event": "usage", **u1}, {"t": "T2", "event": "usage", **u2}], 1000)
        self.run_with("new", [{"t": "T3", "event": "run started", "tickets": []}], 2000)
        self.assertEqual(record.last_usage(), {**u2, "account": None, "seen": "T2"})


class RunRecord(unittest.TestCase):
    """The account at each session start and whenever it changes; usage whenever its numbers change."""

    def setUp(self):
        from deck import runner
        patcher = mock.patch.object(record, "event")
        self.events = patcher.start()
        self.addCleanup(patcher.stop)
        with mock.patch.object(record, "last_usage", return_value=None):
            self.r = runner.Runner({"name": "w"})
        self.r.login = mock.Mock()

    def kinds(self):
        return [(c.args[1], c.kwargs) for c in self.events.call_args_list]

    def test_the_account_is_written_when_it_changes_and_at_each_session_start(self):
        self.r.login.current.return_value = "a@example.com"
        self.r.note_account("run")
        self.r.note_account("run")  # unchanged: nothing written
        self.r.note_account("run", force=True)  # a session starts
        self.r.login.current.return_value = "b@example.com"
        self.r.note_account("run")
        self.assertEqual(self.kinds(), [("account", {"account": "a@example.com"})] * 2
                         + [("account", {"account": "b@example.com"})])

    def test_usage_is_written_when_its_numbers_change(self):
        self.r.login.current.return_value = "a@example.com"
        self.r.note_usage("run", account.usage(EVENT))
        self.r.note_usage("run", account.usage(EVENT))
        self.assertEqual(len(self.events.call_args_list), 1)
        self.assertEqual(self.events.call_args.kwargs["account"], "a@example.com")
        self.assertEqual(self.r.usage["five_hour"], {"percent": 27, "resets": 1800000000})
        self.assertIn("seen", self.r.usage)
        more = json.loads(json.dumps(EVENT))
        more["rate_limit_info"]["unifiedWindows"]["seven_day"]["utilization"] = 0.6
        self.r.note_usage("run", account.usage(more))
        self.assertEqual(len(self.events.call_args_list), 2)
        self.assertEqual(self.r.usage["seven_day"]["percent"], 60)

    def test_usage_under_a_new_login_is_written_with_that_account(self):
        self.r.login.current.return_value = "a@example.com"
        self.r.note_usage("run", account.usage(EVENT))
        self.r.login.current.return_value = "b@example.com"
        self.r.note_usage("run", account.usage(EVENT))
        self.assertEqual([c.kwargs["account"] for c in self.events.call_args_list], ["a@example.com", "b@example.com"])

    def test_unchanged_usage_is_still_written_now_and_then_and_its_seen_time_moves(self):
        from deck import runner
        self.r.login.current.return_value = "a@example.com"
        with mock.patch.object(runner.time, "monotonic", side_effect=[0, 10, runner.USAGE_EVERY + 1]), \
                mock.patch.object(record, "now", side_effect=["T0", "T1", "T2"]):
            for _ in range(3):
                self.r.note_usage("run", account.usage(EVENT))
                if self.r.usage["seen"] == "T1":
                    self.assertEqual(len(self.events.call_args_list), 1)  # unchanged and recent: not written
        self.assertEqual(len(self.events.call_args_list), 2)
        self.assertEqual(self.r.usage["seen"], "T2")


if __name__ == "__main__":
    unittest.main()
