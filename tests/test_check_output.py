import unittest

from deck import checks

OUTPUT = """Checking samples
Row 4, column B is empty
  detail line
Row 12, total does not add up
Row 4, column C is empty
10 of 12 samples answer
"""


class ReadCheckOutput(unittest.TestCase):
    def test_failing_rows_and_summary(self):
        out = checks.read_check_output(OUTPUT, r"^Row (\d+),", "samples answer")
        self.assertEqual(out.failing, ["4", "12"])
        self.assertEqual(out.summary, "10 of 12 samples answer")

    def test_clean_output(self):
        out = checks.read_check_output("12 of 12 samples answer\n", r"^Row (\d+),", "samples answer")
        self.assertEqual(out.failing, [])
        self.assertEqual(out.summary, "12 of 12 samples answer")

    def test_no_summary_line(self):
        out = checks.read_check_output("Row 1, bad\n", r"^Row (\d+),", "samples answer")
        self.assertEqual(out.failing, ["1"])
        self.assertIsNone(out.summary)

    def test_new_failures_are_those_not_in_the_baseline(self):
        self.assertEqual(checks.new_failures(["4"], ["4", "12"]), ["12"])
        self.assertEqual(checks.new_failures(["4", "12"], ["4"]), [])


class LeftUncommitted(unittest.TestCase):
    def test_only_files_untracked_before_the_run_are_ignored(self):
        before = {"?? scratch.txt", " M already-changed.py"}
        after = {"?? scratch.txt", " M already-changed.py", "?? new.txt"}
        self.assertEqual(checks.left_uncommitted(before, after), [" M already-changed.py", "?? new.txt"])

    def test_clean_after_the_run(self):
        self.assertEqual(checks.left_uncommitted({"?? scratch.txt"}, {"?? scratch.txt"}), [])

    def test_porcelain_keeps_the_leading_space_of_the_first_line(self):
        self.assertEqual(checks.porcelain_lines(" M a.py\n?? b.txt\n"), {" M a.py", "?? b.txt"})


if __name__ == "__main__":
    unittest.main()
