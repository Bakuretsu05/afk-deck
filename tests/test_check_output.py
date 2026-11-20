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


if __name__ == "__main__":
    unittest.main()
