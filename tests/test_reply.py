import json
import os
import tempfile
import unittest
from unittest import mock

from deck import app, record


class OpenInFull(unittest.TestCase):
    """The panel shows the start of the last reply; Open in full shows all of it."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        runs = os.path.join(tmp.name, "runs")
        patcher = mock.patch.object(record, "RUNS", runs)
        patcher.start()
        self.addCleanup(patcher.stop)
        tickets = os.path.join(tmp.name, "ws", "tickets")
        os.makedirs(tickets)
        os.makedirs(os.path.join(runs, "r1"))
        self.reply = "Built 07.\n" + "line <b>\n" * 400 + "the end"
        record.write_text("r1", "07-reply.md", self.reply)
        for kind, extra in [("run started", {"tickets": ["07"]}),
                            ("ticket started", {"ticket": "07", "title": "Seven", "file": "07-seven.md"}),
                            ("session ended", {"ticket": "07", "exit": 0, "reply_file": "07-reply.md"}),
                            ("ticket finished", {"ticket": "07", "state": "BUILT", "seconds": 5}),
                            ("run finished", {})]:
            record.event("r1", kind, **extra)
        ws = {"name": "w", "repo": os.path.join(tmp.name, "ws"), "tickets": "tickets"}
        self.client = app.make_app(ws).test_client()

    def test_the_state_carries_only_the_start_of_the_reply(self):
        t = self.client.get("/api/state").get_json()["tickets"][0]
        self.assertEqual(t["reply"], self.reply[:app.REPLY_PREVIEW])
        self.assertTrue(t["reply_cut"])

    def test_open_in_full_shows_the_whole_reply(self):
        r = self.client.get("/reply/r1/07")
        self.assertEqual(r.status_code, 200)
        body = r.get_data(as_text=True)
        self.assertIn("the end", body)
        self.assertEqual(body.count("line &lt;b&gt;"), 400)

    def test_an_unknown_run_or_ticket_is_not_found(self):
        self.assertEqual(self.client.get("/reply/r2/07").status_code, 404)
        self.assertEqual(self.client.get("/reply/r1/08").status_code, 404)
        self.assertEqual(self.client.get("/reply/..%5Cr1/07").status_code, 404)


if __name__ == "__main__":
    unittest.main()
