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


if __name__ == "__main__":
    unittest.main()
