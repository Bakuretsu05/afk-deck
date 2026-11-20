import json
import os
import shutil
import unittest
from unittest import mock

from deck import record

OUT = os.path.join(record.ROOT, "out", "test-note-runs")


class NotesInTheRecord(unittest.TestCase):
    def test_notes_are_counted_and_the_last_kept(self):
        run = record.fold([
            {"t": "a", "event": "run started", "tickets": ["01"]},
            {"t": "b", "event": "note", "ticket": None, "text": "before"},
            {"t": "c", "event": "ticket started", "ticket": "01", "title": "A"},
            {"t": "d", "event": "note", "ticket": "01", "text": "during"},
        ])
        self.assertEqual(run["notes"], 2)
        self.assertEqual(run["last_note"], {"t": "d", "ticket": "01"})

    def test_a_run_with_no_note(self):
        run = record.fold([{"t": "a", "event": "run started", "tickets": ["01"]}])
        self.assertEqual(run["notes"], 0)
        self.assertIsNone(run["last_note"])

    def test_the_running_ticket(self):
        run = record.fold([
            {"t": "a", "event": "run started", "tickets": ["01", "02"]},
            {"t": "b", "event": "ticket started", "ticket": "01"},
            {"t": "c", "event": "ticket finished", "ticket": "01", "state": "BUILT"},
            {"t": "d", "event": "ticket started", "ticket": "02"},
        ])
        self.assertEqual(record.running_ticket(run), "02")
        run["tickets"]["02"]["state"] = "BUILT"
        self.assertIsNone(record.running_ticket(run))


class SaveNote(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(OUT, ignore_errors=True)
        os.makedirs(OUT)
        patch = mock.patch.object(record, "RUNS", OUT)
        patch.start()
        self.addCleanup(patch.stop)
        from deck.app import make_app
        ws = {"name": "w", "repo": OUT, "tickets": "tickets"}
        self.client = make_app(ws).test_client()

    def events(self, run):
        with open(os.path.join(OUT, run, record.EVENTS), encoding="utf-8") as f:
            return [json.loads(line) for line in f]

    def test_no_run_no_note(self):
        r = self.client.post("/api/note", json={"text": "hello"})
        self.assertEqual(r.status_code, 409)

    def test_a_note_goes_to_the_latest_run(self):
        os.makedirs(os.path.join(OUT, "r1"))
        record.event("r1", "run started", tickets=["01"])
        record.event("r1", "ticket started", ticket="01")
        r = self.client.post("/api/note", json={"text": "  the stage looked stuck  "})
        self.assertEqual(r.status_code, 200)
        note = self.events("r1")[-1]
        self.assertEqual(note["event"], "note")
        self.assertEqual(note["text"], "the stage looked stuck")
        self.assertIsNone(note["ticket"])  # the program is not running this run: no ticket is running
        self.assertEqual(r.get_json()["notes"], 1)

    def test_a_note_during_a_run_carries_the_running_ticket(self):
        os.makedirs(os.path.join(OUT, "r1"))
        record.event("r1", "run started", tickets=["01", "02"])
        record.event("r1", "ticket started", ticket="01")
        record.event("r1", "ticket finished", ticket="01", state="BUILT")
        record.event("r1", "ticket started", ticket="02")
        live = mock.Mock(run="r1", busy=True)
        with mock.patch("deck.app.Runner", return_value=live):
            from deck.app import make_app
            client = make_app({"name": "w", "repo": OUT, "tickets": "tickets"}).test_client()
        r = client.post("/api/note", json={"text": "watching 02"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.events("r1")[-1]["ticket"], "02")
        self.assertEqual(r.get_json()["last_note"]["ticket"], "02")

    def test_a_note_that_could_not_be_written_is_not_reported_saved(self):
        os.makedirs(os.path.join(OUT, "r1"))
        record.event("r1", "run started", tickets=["01"])
        with mock.patch.object(record, "event", return_value=False):
            r = self.client.post("/api/note", json={"text": "lost"})
        self.assertEqual(r.status_code, 500)

    def test_an_empty_note_is_not_saved(self):
        os.makedirs(os.path.join(OUT, "r1"))
        record.event("r1", "run started", tickets=["01"])
        for body in ({"text": "   \n "}, {"text": ""}, {}, {"text": 5}):
            self.assertEqual(self.client.post("/api/note", json=body).status_code, 400)
        self.assertEqual([e["event"] for e in self.events("r1")], ["run started"])


if __name__ == "__main__":
    unittest.main()
