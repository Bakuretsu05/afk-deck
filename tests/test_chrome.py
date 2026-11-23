"""The Chrome check's reply, read against the settings' browsers (made-up replies and ids)."""
import json
import unittest

from deck import chrome, record

OURS = ["11111111-aaaa-4aaa-8aaa-111111111111", "22222222-bbbb-4bbb-8bbb-222222222222"]
OTHER = "99999999-ffff-4fff-8fff-999999999999"


def reply(result, is_error=False):
    return json.dumps({"type": "result", "is_error": is_error, "result": result})


def browser(device, name):
    return {"deviceId": device, "name": name, "osPlatform": "Windows", "isLocal": True}


class ReadReply(unittest.TestCase):
    def test_one_of_this_pcs_browsers_listed(self):
        text = "```\n" + json.dumps([browser(OURS[1], "Browser 1")]) + "\n```"
        got = chrome.read_reply(reply(text), OURS)
        self.assertTrue(got["ok"])
        self.assertEqual(got["listed"], [{"id": OURS[1], "name": "Browser 1", "ours": True}])

    def test_none_listed(self):
        got = chrome.read_reply(reply("[]"), OURS)
        self.assertFalse(got["ok"])
        self.assertEqual(got["listed"], [])

    def test_only_another_machines_browser_is_shown_and_not_used(self):
        got = chrome.read_reply(reply(json.dumps([browser(OTHER, "Laptop")])), OURS)
        self.assertFalse(got["ok"])
        self.assertEqual(got["listed"], [{"id": OTHER, "name": "Laptop", "ours": False}])

    def test_ours_among_others_each_with_its_own_name(self):
        text = json.dumps([browser(OTHER, "Laptop"), browser(OURS[0], "Work")])
        got = chrome.read_reply(reply(text), OURS)
        self.assertTrue(got["ok"])
        self.assertEqual([(b["name"], b["ours"]) for b in got["listed"]], [("Laptop", False), ("Work", True)])

    def test_an_error_or_no_json_is_no_chrome_with_its_reason(self):
        got = chrome.read_reply(reply("Browser extension is not connected", is_error=True), OURS)
        self.assertEqual((got["ok"], got["error"]), (False, "Browser extension is not connected"))
        self.assertEqual(chrome.read_reply("", OURS)["error"], "no answer")

    def test_a_workspace_with_no_browsers_never_checks(self):
        self.assertFalse(chrome.wanted({"browsers": []}))
        self.assertFalse(chrome.wanted({}))
        self.assertTrue(chrome.wanted({"browsers": OURS}))


class Fold(unittest.TestCase):
    def test_a_ticket_paused_for_chrome_shows_chrome_and_carry_on_starts_it_again(self):
        events = [
            {"t": "t1", "event": "run started", "tickets": ["01", "02"]},
            {"t": "t2", "event": "baseline", "failing": []},
            {"t": "t3", "event": "chrome check", "ticket": "01", "ok": False, "account": "a",
             "listed": [{"id": OTHER, "name": "Laptop", "ours": False}]},
            {"t": "t4", "event": "chrome missing", "ticket": "01", "account": "a", "why": "no Chrome for a"},
            {"t": "t5", "event": "run stopped", "why": "no Chrome for a"},
        ]
        run = record.fold(events)
        self.assertEqual(run["tickets"]["01"]["state"], "CHROME")
        self.assertEqual(run["chrome"]["listed"][0]["ours"], False)
        plan = record.carry_plan(events)
        self.assertEqual((plan["ticket"], plan["state"], plan["recheck"]), ("01", "CHROME", False))
        self.assertEqual(plan["rest"], ["01", "02"])  # never started: built from its turn, checked again

    def test_paused_mid_ticket_carry_on_rechecks_it(self):
        events = [
            {"t": "t1", "event": "run started", "tickets": ["01"]},
            {"t": "t2", "event": "ticket started", "ticket": "01", "title": "A", "file": "01-a.md", "head": "h"},
            {"t": "t3", "event": "chrome missing", "ticket": "01", "account": "b", "why": "no Chrome for b",
             "session_id": "s-1", "seconds": 40},
            {"t": "t4", "event": "run stopped", "why": "no Chrome for b"},
        ]
        plan = record.carry_plan(events)
        self.assertEqual((plan["state"], plan["recheck"], plan["session_id"]), ("CHROME", True, "s-1"))
        self.assertEqual(plan["why"], "no Chrome for b")


if __name__ == "__main__":
    unittest.main()
