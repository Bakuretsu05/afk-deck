import os
import shutil
import tempfile
import unittest

from deck import tickets


SAMPLE = """> preamble

# 07: Add a greeting file

**Category:** enhancement
**Status:** ready-for-agent
**Blocked by:** 03, 05

## Comments
**Status:** this one is in Comments and is not the Status line
"""


class ReadTicket(unittest.TestCase):
    def setUp(self):
        out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "out")
        os.makedirs(out, exist_ok=True)
        self.dir = tempfile.mkdtemp(dir=out)
        self.addCleanup(shutil.rmtree, self.dir, True)

    def write(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def test_reads_number_title_status_and_blockers(self):
        t = tickets.read_ticket(self.write("07-add-greeting.md", SAMPLE))
        self.assertEqual(t.number, "07")
        self.assertEqual(t.title, "Add a greeting file")
        self.assertEqual(t.status, "ready-for-agent")
        self.assertEqual(t.blocked_by, ["03", "05"])
        self.assertTrue(t.ready)

    def test_three_digit_number_comes_before_the_first_dash(self):
        t = tickets.read_ticket(self.write("114-big-one.md", "# 114: Big\n**Status:** built (2026-11-20)\n"))
        self.assertEqual(t.number, "114")
        self.assertEqual(t.status, "built (2026-11-20)")
        self.assertFalse(t.ready)
        self.assertEqual(t.blocked_by, [])

    def test_blocked_by_none_is_empty(self):
        t = tickets.read_ticket(self.write("02-x.md", "# 02: X\n**Status:** ready-for-agent\n**Blocked by:** none, can start immediately\n"))
        self.assertEqual(t.blocked_by, [])

    def test_lists_tickets_in_number_order_and_skips_other_files(self):
        self.write("100-c.md", "# 100: C\n**Status:** ready-for-agent\n")
        self.write("09-b.md", "# 09: B\n**Status:** ready-for-agent\n")
        self.write("README.md", "# readme\n")
        self.write("1-too-short.md", "# 1: no\n**Status:** ready-for-agent\n")
        self.assertEqual([t.number for t in tickets.list_tickets(self.dir)], ["09", "100"])


if __name__ == "__main__":
    unittest.main()
