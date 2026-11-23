import os
import sys
import tempfile
import time
import unittest
from unittest import mock

from deck import notice, record


class ToastXml(unittest.TestCase):
    def test_title_and_text_are_escaped(self):
        xml = notice.toast_xml("AFK Deck", "Finished: 1 of 2 built <a & b>")
        self.assertIn("<text>AFK Deck</text>", xml)
        self.assertIn("<text>Finished: 1 of 2 built &lt;a &amp; b&gt;</text>", xml)


class FinishText(unittest.TestCase):
    def test_counts_built_out_of_tickets_not_left_out(self):
        run = record.fold([
            {"t": "a", "event": "run started", "tickets": ["01", "02", "03", "04"]},
            {"t": "b", "event": "tick", "ticket": "04", "tick": "build", "on": False},
            {"t": "c", "event": "ticket started", "ticket": "01", "title": "A"},
            {"t": "d", "event": "ticket finished", "ticket": "01", "state": "BUILT"},
            {"t": "e", "event": "ticket started", "ticket": "02", "title": "B"},
            {"t": "f", "event": "ticket finished", "ticket": "02", "state": "BUILT, NO REVIEW"},
            {"t": "g", "event": "ticket skipped", "ticket": "03", "title": "C"},
            {"t": "h", "event": "run finished"},
        ])
        self.assertEqual(notice.finish_text(run), "Finished: 2 of 3 built")


class Send(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patch = mock.patch.object(record, "RUNS", self.tmp.name)
        patch.start()
        self.addCleanup(patch.stop)
        os.makedirs(os.path.join(self.tmp.name, "r1"))

    def sent(self, exe):
        with mock.patch.object(notice, "POWERSHELL", exe):
            notice.send("r1", "finish", "Finished: 1 of 1 built").join(30)
        return [e for e in record.read_events("r1") if e["event"] == "notice"]

    def test_a_missing_powershell_is_recorded_as_failed(self):
        [e] = self.sent(os.path.join(self.tmp.name, "no-powershell.exe"))
        self.assertEqual((e["what"], e["ok"], e["text"]), ("finish", False, "Finished: 1 of 1 built"))
        self.assertTrue(e["error"])

    def test_a_powershell_that_exits_with_an_error_is_recorded_as_failed(self):
        [e] = self.sent(sys.executable)  # Python refuses PowerShell's arguments: exit 2
        self.assertFalse(e["ok"])
        self.assertIn("exit 2", e["error"])

    def test_the_scripts_own_error_comes_back_as_its_message(self):
        # Real PowerShell, XML it cannot load: it fails before any notice is shown.
        with mock.patch.object(notice, "toast_xml", lambda title, text: "<not xml"):
            notice.send("r1", "finish", "x").join(60)
        [e] = [e for e in record.read_events("r1") if e["event"] == "notice"]
        self.assertFalse(e["ok"])
        self.assertTrue(e["error"].startswith("exit 1: "), e["error"])
        self.assertNotIn("CLIXML", e["error"])

    def test_send_never_waits(self):
        with mock.patch.object(notice.subprocess, "Popen") as popen:
            popen.return_value.communicate.side_effect = lambda timeout: time.sleep(1) or (b"", b"")
            popen.return_value.returncode = 0
            t0 = time.monotonic()
            th = notice.send("r1", "finish", "x")
            self.assertLess(time.monotonic() - t0, 0.5)
            th.join(10)
        [e] = [e for e in record.read_events("r1") if e["event"] == "notice"]
        self.assertTrue(e["ok"])


class FoldNotices(unittest.TestCase):
    def test_the_run_keeps_its_notices(self):
        run = record.fold([
            {"t": "a", "event": "run started", "tickets": ["01"]},
            {"t": "b", "event": "run finished"},
            {"t": "c", "event": "notice", "what": "finish", "text": "Finished: 0 of 1 built", "ok": False, "error": "x"},
        ])
        self.assertEqual(run["notices"], [{"t": "c", "what": "finish", "ok": False}])


if __name__ == "__main__":
    unittest.main()
