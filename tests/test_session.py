import os
import unittest
from unittest import mock

from deck import runner
from deck.tickets import Ticket


class SessionStart(unittest.TestCase):
    def test_child_environment_is_cleared_of_the_markers(self):
        env = {"PATH": "x", "AI_AGENT": "1", "__PM_AI_MONITORED": "1", "CLAUDECODE": "1",
               "CLAUDE_PID": "9", "CLAUDE_CODE_ENTRYPOINT": "cli", "CLAUDE_CODE_SESSION_ID": "s",
               "CLAUDE_CONFIG_DIR": "kept"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(sorted(runner.session_env()), ["CLAUDE_CONFIG_DIR", "PATH"])

    def test_prompt_names_the_ticket_and_carries_the_rules_line(self):
        ws = {"tickets": ".scratch\\hub\\issues", "rules": "Read the rules first."}
        p = runner.prompt(ws, Ticket("07", "07-add-greeting.md"))
        self.assertEqual(p, "/implement .scratch\\hub\\issues\\07-add-greeting.md\n\nRead the rules first.")

    def test_prompt_carries_one_line_per_tick_that_is_off(self):
        ws = {"tickets": "tickets", "rules": "Read RULES.md first."}
        t = Ticket("07", "07-a.md")
        self.assertEqual(runner.prompt(ws, t, review=False, clicks=True),
                         "/implement tickets\\07-a.md\n\nRead RULES.md first.\n\n" + runner.REVIEW_OFF)
        self.assertEqual(runner.prompt(ws, t, review=True, clicks=False),
                         "/implement tickets\\07-a.md\n\nRead RULES.md first.\n\n" + runner.CLICKS_OFF)
        both = runner.prompt(ws, t, review=False, clicks=False)
        self.assertEqual(both.split("\n\n")[2:], [runner.REVIEW_OFF, runner.CLICKS_OFF])

    def test_the_off_lines_are_worded_as_the_design_gives_them(self):
        self.assertEqual(runner.REVIEW_OFF, "Review is off for this ticket: no /code-review; the Status says "
                                            "`built, not reviewed`")
        self.assertEqual(runner.CLICKS_OFF, "Clicks are off for this ticket: no browser; write "
                                            "`not clicked (switched off)` under Comments")


class Ticks(unittest.TestCase):
    """A waiting ticket's ticks change during a run and are taken as its turn comes; then they lock."""

    def setUp(self):
        patcher = mock.patch.object(runner.record, "event")
        self.events = patcher.start()
        self.addCleanup(patcher.stop)
        self.r = runner.Runner({"name": "w"})
        self.r.run = "run-x"
        self.r.waiting = {"01", "03"}
        self.r.ticks = {"01": {"review": True, "clicks": True}, "03": {"review": False, "clicks": True}}

    def test_a_waiting_tickets_clicks_tick_reaches_its_turn(self):
        self.assertTrue(self.r.set_tick("03", "clicks", False))
        self.assertEqual(self.r._take("03"), {"review": False, "clicks": False, **runner.DEFAULT_MODEL})
        self.events.assert_called_with("run-x", "tick", ticket="03", tick="clicks", on=False)

    def test_a_started_tickets_ticks_are_locked(self):
        self.assertEqual(self.r._take("01"), {"review": True, "clicks": True, **runner.DEFAULT_MODEL})
        self.assertFalse(self.r.set_tick("01", "review", False))
        self.assertFalse(self.r.set_tick("01", "build", False))

    def test_a_left_out_ticket_is_not_taken(self):
        self.assertTrue(self.r.set_tick("01", "build", False))
        self.assertIsNone(self.r._take("01"))

    def test_review_and_clicks_change_only_while_build_is_on(self):
        self.r.set_tick("01", "build", False)
        self.assertFalse(self.r.set_tick("01", "review", False))
        self.r.set_tick("01", "build", True)
        self.assertTrue(self.r.set_tick("01", "review", False))

    def test_an_unknown_tick_or_ticket_is_refused(self):
        self.assertFalse(self.r.set_tick("01", "colour", False))
        self.assertFalse(self.r.set_tick("77", "review", False))


if __name__ == "__main__":
    unittest.main()
