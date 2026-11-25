"""Ticket 17: each ticket's sessions start with --model and --effort, the run's default or its own; a carry-on
and a fix session carry the same; the Chrome check keeps --model haiku."""
import unittest
from unittest import mock

from deck import chrome, record, runner, stream
from deck.tickets import Ticket


def flag(cmd, name):
    return cmd[cmd.index(name) + 1] if name in cmd else None


class Choices(unittest.TestCase):
    def test_the_default_is_opus_at_medium_when_the_settings_name_none(self):
        self.assertEqual(runner.default_model({"name": "w"}), {"model": "claude-opus-5-5", "effort": "medium"})

    def test_the_settings_entry_gives_the_default_and_an_unknown_value_falls_back(self):
        ws = {"model": {"model": "claude-fable-5-2", "effort": "turbo"}}
        self.assertEqual(runner.default_model(ws), {"model": "claude-fable-5-2", "effort": "medium"})

    def test_a_tickets_own_pick_wins_each_one_on_its_own(self):
        default = {"model": "claude-opus-5-5", "effort": "high"}
        self.assertEqual(runner.chosen(default, {}), default)
        self.assertEqual(runner.chosen(default, {"model": "claude-sonnet-5-5"}),
                         {"model": "claude-sonnet-5-5", "effort": "high"})
        self.assertEqual(runner.chosen(default, {"model": "gpt", "effort": "low"}),
                         {"model": "claude-opus-5-5", "effort": "low"})

    def test_the_command_carries_model_and_effort(self):
        cmd = runner.session_command("go", model={"model": "claude-haiku-5-5", "effort": "max"})
        self.assertEqual((flag(cmd, "--model"), flag(cmd, "--effort")), ("claude-haiku-5-5", "max"))
        plain = runner.session_command("go")
        self.assertEqual((flag(plain, "--model"), flag(plain, "--effort")), ("claude-opus-5-5", "medium"))

    def test_the_chrome_check_keeps_haiku_and_names_no_effort(self):
        cmd = chrome.command("claude.exe")
        self.assertEqual(flag(cmd, "--model"), "haiku")
        self.assertNotIn("--effort", cmd)


class Commands(unittest.TestCase):
    """The commands a run's sessions are started with, `_start` and `_watch` replaced."""

    def setUp(self):
        self.events = []
        for name, fn in (("event", lambda run, kind, **f: self.events.append((kind, f))),
                         ("write_text", lambda *a, **k: None)):
            p = mock.patch.object(runner.record, name, fn)
            p.start()
            self.addCleanup(p.stop)
        self.r = runner.Runner({"name": "w", "tickets": "tickets", "rules": "R",
                                "model": {"model": "claude-opus-5-5", "effort": "high"}})
        self.r.default = runner.default_model(self.r.ws)
        self.r.run = "run-x"
        self.r.waiting = {"01", "02"}
        self.r.ticks = {"01": {"review": True, "clicks": True}, "02": {"review": True, "clicks": True}}
        self.commands, self.outcomes = [], []

        def start(run, nn, command, text, resume=None, fix=False, cwd=None):
            self.commands.append(command)
            return None, {}
        self.r._start = start

        def watch(run, nn, p, started, fix=False, budget=None, **kw):
            s = stream.Stream(session_id="sess-1", reply="done")
            if self.outcomes and self.outcomes.pop(0) == "limit":
                s.limit, s.is_error, s.reply = "You've hit your session limit", True, None
            return 0, s, False
        self.r._watch = watch
        self.r._wait_limit = lambda run, nn, s: "the reset passed"

    def run_sessions(self, nn, outcomes):
        self.outcomes = list(outcomes)
        use = self.r._take(nn)
        self.r._sessions("run-x", Ticket(nn, f"{nn}-x.md"), "the prompt", model=use)
        return use

    def test_a_ticket_with_no_own_pick_runs_on_the_default(self):
        self.run_sessions("01", ["done"])
        self.assertEqual((flag(self.commands[0], "--model"), flag(self.commands[0], "--effort")),
                         ("claude-opus-5-5", "high"))

    def test_a_ticket_with_its_own_runs_on_it_and_its_carry_on_too(self):
        self.assertTrue(self.r.set_own("02", "model", "claude-sonnet-5-5"))
        self.assertTrue(self.r.set_own("02", "effort", "low"))
        self.run_sessions("02", ["limit", "done"])
        self.assertEqual(len(self.commands), 2)
        self.assertIsNone(flag(self.commands[0], "--resume"))
        self.assertEqual(flag(self.commands[1], "--resume"), "sess-1")
        for cmd in self.commands:
            self.assertEqual((flag(cmd, "--model"), flag(cmd, "--effort")), ("claude-sonnet-5-5", "low"))

    def test_a_pick_set_back_to_default_runs_on_the_default(self):
        self.r.set_own("02", "model", "claude-sonnet-5-5")
        self.r.set_own("02", "model", None)
        self.run_sessions("02", ["done"])
        self.assertEqual(flag(self.commands[0], "--model"), "claude-opus-5-5")

    def test_a_started_tickets_picks_are_locked_and_unknown_ones_refused(self):
        self.assertFalse(self.r.set_own("01", "model", "gpt-5"))
        self.assertFalse(self.r.set_own("01", "colour", "red"))
        self.r._take("01")
        self.assertFalse(self.r.set_own("01", "model", "claude-haiku-5-5"))

    def test_a_carried_on_ticket_keeps_the_model_it_was_started_with(self):
        plan = {"ticket": "02", "model": {"model": "claude-opus-5-5", "effort": "medium"},
                "started": {"file": "02-x.md", "model": "claude-fable-5-2", "effort": "xhigh"}}
        _, ticks = runner.stopped_ticket(plan)
        self.assertEqual((ticks["model"], ticks["effort"]), ("claude-fable-5-2", "xhigh"))
        old = dict(plan, started={"file": "02-x.md"})  # a run recorded before ticket 17
        self.assertEqual(runner.stopped_ticket(old)[1]["model"], "claude-opus-5-5")


class Fold(unittest.TestCase):
    """The run record keeps the run's default, a waiting ticket's own picks, and what a started one runs on."""

    def events(self, *more):
        base = [{"t": "2026-11-25T10:00:00", "event": "run started", "tickets": ["01", "02"],
                 "model": {"model": "claude-opus-5-5", "effort": "medium"}, "own": {"02": {"effort": "low"}}}]
        return base + [dict(e, t="2026-11-25T10:00:01") for e in more]

    def test_picks_change_while_waiting_and_lock_once_started(self):
        run = record.fold(self.events(
            {"event": "own pick", "ticket": "02", "pick": "model", "value": "claude-sonnet-5-5"},
            {"event": "ticket started", "ticket": "02", "file": "02-x.md", "model": "claude-sonnet-5-5", "effort": "low"},
            {"event": "own pick", "ticket": "02", "pick": "model", "value": None}))
        t = run["tickets"]["02"]
        self.assertEqual(run["model"], {"model": "claude-opus-5-5", "effort": "medium"})
        self.assertEqual(t["own"], {"model": "claude-sonnet-5-5", "effort": "low"})
        self.assertEqual((t["model"], t["effort"]), ("claude-sonnet-5-5", "low"))
        self.assertEqual(run["tickets"]["01"]["own"], {})

    def test_carry_plan_keeps_the_waiting_tickets_picks_and_the_default(self):
        plan = record.carry_plan(self.events({"event": "run stopped", "why": "Stop clicked"}))
        self.assertEqual(plan["own"]["02"], {"effort": "low"})
        self.assertEqual(plan["model"]["effort"], "medium")


class DefaultOnThePage(unittest.TestCase):
    """The page's default pickers write the settings entry; a new program reading the file shows them."""

    def setUp(self):
        import json
        import os
        import shutil
        self.json = json
        out = os.path.join(record.ROOT, "out", "test-model")
        shutil.rmtree(out, ignore_errors=True)
        os.makedirs(os.path.join(out, "tickets"))
        p = mock.patch.object(record, "RUNS", os.path.join(out, "runs"))
        p.start()
        self.addCleanup(p.stop)
        self.settings = os.path.join(out, "settings.json")
        with open(self.settings, "w", encoding="utf-8") as f:
            json.dump({"workspaces": [{"name": "w", "repo": out, "tickets": "tickets", "rules": "R"}]}, f)

    def client(self):
        from deck.app import make_app
        with open(self.settings, encoding="utf-8") as f:
            ws = self.json.load(f)["workspaces"][0]
        return make_app(ws, self.settings).test_client()

    def test_a_changed_default_is_written_and_shown_after_a_restart(self):
        c = self.client()
        self.assertEqual(c.get("/api/state").get_json()["model"], {"model": "claude-opus-5-5", "effort": "medium"})
        self.assertEqual(c.post("/api/model", json={"effort": "xhigh"}).status_code, 200)
        self.assertEqual(c.post("/api/model", json={"model": "claude-sonnet-5-5"}).status_code, 200)
        self.assertEqual(c.post("/api/model", json={"model": "gpt-5"}).status_code, 400)
        with open(self.settings, encoding="utf-8") as f:
            self.assertEqual(self.json.load(f)["workspaces"][0]["model"],
                             {"model": "claude-sonnet-5-5", "effort": "xhigh"})
        self.assertEqual(self.client().get("/api/state").get_json()["model"],
                         {"model": "claude-sonnet-5-5", "effort": "xhigh"})

    def test_a_pick_on_a_ticket_not_waiting_is_refused(self):
        r = self.client().post("/api/own", json={"ticket": "01", "pick": "model", "value": "claude-haiku-5-5"})
        self.assertEqual(r.status_code, 409)


if __name__ == "__main__":
    unittest.main()
