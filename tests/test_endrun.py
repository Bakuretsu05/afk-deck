"""The end of a run: which tickets need the click pass, and the run's facts for the field notes (made-up)."""
import os
import shutil
import unittest

from deck import endrun, record

OUT = os.path.join(record.ROOT, "out", "test-endrun")


def run_of(**tickets):
    return {"order": list(tickets), "tickets": tickets}


class SkippedClicks(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(OUT, ignore_errors=True)
        os.makedirs(os.path.join(OUT, "t"))
        self.addCleanup(shutil.rmtree, OUT, True)
        self.ws = {"repo": OUT, "tickets": "t", "rules": "R"}

    def write(self, name, comments):
        with open(os.path.join(OUT, "t", name), "w", encoding="utf-8") as f:
            f.write("# x\n\n**Status:** built (2026-11-23)\n\n## Comments\n\n" + comments)

    def test_only_built_tickets_with_clicks_on_that_skipped_and_got_no_pass(self):
        self.write("01-a.md", "- Clicks skipped: no browser answered\n")
        self.write("02-b.md", "- clicked the page\n")
        self.write("03-c.md", "Clicks skipped: no browser\n\nClick pass: clicked Start, the banner showed\n")
        self.write("04-d.md", "- Clicks skipped: no browser\n")
        self.write("05-e.md", "- Clicks skipped: no browser\n")
        run = run_of(**{"01": {"state": "BUILT", "file": "01-a.md"}, "02": {"state": "BUILT", "file": "02-b.md"},
                        "03": {"state": "FIXED", "file": "03-c.md"},
                        "04": {"state": "BUILT", "file": "04-d.md", "clicks": False},
                        "05": {"state": "FAILED", "file": "05-e.md"}})
        self.assertEqual(endrun.skipped_clicks(self.ws, run), [("01", "01-a.md")])

    def test_the_click_pass_prompt_names_each_ticket(self):
        p = endrun.click_pass_prompt(self.ws, [("01", "01-a.md"), ("06", "06-f.md")])
        self.assertIn("`t\\01-a.md` (01)", p)
        self.assertIn("`t\\06-f.md` (06)", p)
        self.assertIn("Click pass:", p)


class Digest(unittest.TestCase):
    EVENTS = [
        {"t": "2026-11-23T10:00:00+00:00", "event": "account", "account": "first@example.invalid"},
        {"t": "2026-11-23T10:05:00+00:00", "event": "limit", "ticket": "01", "account": "first@example.invalid"},
        {"t": "2026-11-23T10:35:00+00:00", "event": "limit over", "ticket": "01", "why": "the login changed",
         "seconds": 1800},
        {"t": "2026-11-23T10:36:00+00:00", "event": "account", "account": "second@example.invalid"},
        {"t": "2026-11-23T10:40:00+00:00", "event": "chrome missing", "ticket": "02",
         "account": "second@example.invalid", "why": "no Chrome for second@example.invalid"},
        {"t": "2026-11-23T10:41:00+00:00", "event": "run stopped", "why": "no Chrome for second@example.invalid"},
        {"t": "2026-11-23T10:50:00+00:00", "event": "run carried on", "ticket": "02"},
        {"t": "2026-11-23T10:50:10+00:00", "event": "chrome check", "ticket": "02", "ok": True},
        {"t": "2026-11-23T11:00:00+00:00", "event": "ticket finished", "ticket": "02", "state": "FAILED",
         "failed": ["New commit"]},
        {"t": "2026-11-23T11:00:01+00:00", "event": "fix started", "ticket": "02", "failed": ["New commit"]},
        {"t": "2026-11-23T11:10:01+00:00", "event": "ticket finished", "ticket": "02", "state": "FIXED",
         "failed": []},
        {"t": "2026-11-23T11:11:00+00:00", "event": "note", "ticket": "02", "text": "second@example.invalid was slow"},
    ]

    def test_every_stop_pause_wait_gap_and_fix_with_its_cost(self):
        lines = endrun.digest(self.EVENTS)
        text = "\n".join(lines)
        self.assertIn("limit wait on 01, over because the login changed, cost 30 min 0 s", text)
        self.assertIn("pause: no Chrome for account B before or during 02", text)
        self.assertIn("Chrome back, the gap cost 10 min 10 s", text)
        self.assertIn("02 FAILED: New commit", text)
        self.assertIn("fix for 02 worked (FIXED), cost 10 min 0 s", text)
        self.assertIn("Carry on from 02", text)
        self.assertIn("Marvin's note on 02: account B was slow", text)

    def test_no_account_email_ever(self):
        self.assertNotIn("@", "\n".join(endrun.digest(self.EVENTS)))

    def test_the_field_notes_file_is_named_for_the_run(self):
        self.assertEqual(endrun.notes_file("2026-11-23_1124"), "2026-11-23-run-1124.md")



class FoldEnd(unittest.TestCase):
    def test_the_end_sessions_are_no_tickets_and_the_summary_is_folded(self):
        run = record.fold([
            {"t": "t1", "event": "run started", "tickets": ["01"]},
            {"t": "t2", "event": "click pass started", "tickets": ["01"]},
            {"t": "t3", "event": "session started", "ticket": "click-pass"},
            {"t": "t4", "event": "session id", "ticket": "click-pass", "session_id": "s"},
            {"t": "t5", "event": "stage", "ticket": "click-pass", "stage": "Clicking"},
            {"t": "t6", "event": "click pass ended", "exit": 0, "done": ["01"], "left": []},
            {"t": "t7", "event": "summary started"},
            {"t": "t8", "event": "summary ended", "exit": 0, "summary": True, "notes": True,
             "notes_file": "field-notes\2026-11-23-run-1135.md"},
        ])
        self.assertEqual(list(run["tickets"]), ["01"])
        self.assertEqual(run["click_pass"], {"done": ["01"], "left": [], "skipped": False})
        self.assertTrue(run["summary"]["notes"])
        self.assertIsNone(run["ending"])

if __name__ == "__main__":
    unittest.main()
