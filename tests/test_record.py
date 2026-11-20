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

    def test_stages_with_their_times_never_going_back(self):
        run = record.fold([
            {"t": "a", "event": "run started", "tickets": ["01"]},
            {"t": "b", "event": "ticket started", "ticket": "01", "title": "A"},
            {"t": "b", "event": "session started", "ticket": "01"},
            {"t": "b", "event": "stage", "ticket": "01", "stage": "Reading"},
            {"t": "c", "event": "stage", "ticket": "01", "stage": "Building"},
            {"t": "d", "event": "session started", "ticket": "01"},  # carried on: a new reader starts at Reading
            {"t": "d", "event": "stage", "ticket": "01", "stage": "Reading"},
            {"t": "e", "event": "stage", "ticket": "01", "stage": "Committing"},
            {"t": "f", "event": "stage", "ticket": "01", "stage": "Building"},
            {"t": "g", "event": "stage", "ticket": "01", "stage": "Checks"},
        ])
        t = run["tickets"]["01"]
        self.assertEqual(t["stages"], [{"stage": "Reading", "t": "b"}, {"stage": "Building", "t": "c"},
                                       {"stage": "Committing", "t": "e"}, {"stage": "Checks", "t": "g"}])
        self.assertEqual(t["sessions"], 2)


if __name__ == "__main__":
    unittest.main()
