import unittest

from deck import record


class FoldEvents(unittest.TestCase):
    def test_a_built_ticket(self):
        run = record.fold([
            {"t": "2026-11-20T10:00:00+00:00", "event": "run started", "tickets": ["01"]},
            {"t": "2026-11-20T10:00:05+00:00", "event": "ticket started", "ticket": "01", "title": "A", "file": "01-a.md"},
            {"t": "2026-11-20T10:03:00+00:00", "event": "session ended", "ticket": "01", "exit": 0, "reply_file": "01-reply.md"},
            {"t": "2026-11-20T10:03:01+00:00", "event": "check", "ticket": "01", "check": "New commit", "passed": False},
            {"t": "2026-11-20T10:03:02+00:00", "event": "ticket finished", "ticket": "01", "state": "FAILED", "failed": ["New commit"], "seconds": 177},
            {"t": "2026-11-20T10:03:02+00:00", "event": "run finished"},
        ])
        t = run["tickets"]["01"]
        self.assertEqual(t["state"], "FAILED")
        self.assertEqual(t["failed"], ["New commit"])
        self.assertEqual(t["reply_file"], "01-reply.md")
        self.assertEqual(run["finished"], "2026-11-20T10:03:02+00:00")

    def test_a_ticket_still_in_its_session_is_running(self):
        run = record.fold([
            {"t": "x", "event": "run started", "tickets": ["01"]},
            {"t": "y", "event": "ticket started", "ticket": "01", "title": "A"},
        ])
        self.assertEqual(run["tickets"]["01"]["state"], "RUNNING")
        self.assertIsNone(run["finished"])


if __name__ == "__main__":
    unittest.main()
