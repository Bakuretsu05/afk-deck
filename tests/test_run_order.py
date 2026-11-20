import unittest

from deck import record, tickets


class RunOrder(unittest.TestCase):
    def test_numbers_sort_as_numbers(self):
        self.assertEqual(tickets.run_order(["100", "99", "03", "99"]), ["03", "99", "100"])


class Gate(unittest.TestCase):
    STATUS = {"01": "built (2026-11-20)", "02": "done", "03": "held (waiting for a decision)",
              "04": "ready-for-agent", "05": "built, not reviewed (2026-11-20)"}

    def test_no_blockers_goes(self):
        self.assertEqual(tickets.gate([], self.STATUS), ("go", None))

    def test_built_done_and_not_reviewed_blockers_go(self):
        self.assertEqual(tickets.gate(["01", "02", "05"], self.STATUS), ("go", None))

    def test_a_held_blocker_skips(self):
        self.assertEqual(tickets.gate(["01", "03"], self.STATUS), ("skip", "03"))

    def test_a_blocker_skipped_in_this_run_skips(self):
        self.assertEqual(tickets.gate(["04"], self.STATUS, skipped={"04"}), ("skip", "04"))

    def test_a_blocker_not_built_stops(self):
        self.assertEqual(tickets.gate(["01", "04"], self.STATUS), ("stop", "04"))

    def test_a_missing_blocker_stops(self):
        self.assertEqual(tickets.gate(["77"], self.STATUS), ("stop", "77"))

    def test_held_wins_over_not_built(self):
        self.assertEqual(tickets.gate(["04", "03"], self.STATUS), ("skip", "03"))


class FoldRun(unittest.TestCase):
    def test_left_out_skipped_and_blocked(self):
        run = record.fold([
            {"t": "a", "event": "run started", "tickets": ["01", "03", "05", "07"]},
            {"t": "b", "event": "build tick", "ticket": "07", "on": False},
            {"t": "c", "event": "build tick", "ticket": "03", "on": False},
            {"t": "d", "event": "build tick", "ticket": "03", "on": True},
            {"t": "e", "event": "ticket skipped", "ticket": "05", "title": "E", "why": "blocked by 01, held"},
            {"t": "f", "event": "ticket blocked", "ticket": "03", "title": "C", "why": "03 is blocked by 02, not built"},
        ])
        states = {n: t["state"] for n, t in run["tickets"].items()}
        self.assertEqual(states, {"01": "WAITING", "03": "STOPPED", "05": "SKIPPED", "07": "LEFT OUT"})
        self.assertEqual(run["tickets"]["05"]["failed"], ["blocked by 01, held"])

    def test_a_started_ticket_ignores_a_late_tick(self):
        run = record.fold([
            {"t": "a", "event": "run started", "tickets": ["01"]},
            {"t": "b", "event": "ticket started", "ticket": "01", "title": "A"},
            {"t": "c", "event": "build tick", "ticket": "01", "on": False},
        ])
        self.assertEqual(run["tickets"]["01"]["state"], "RUNNING")


if __name__ == "__main__":
    unittest.main()
