import json
import unittest

from deck import stream


def line(obj):
    return json.dumps(obj)


LINES = [
    line({"type": "system", "subtype": "init", "session_id": "abc-1"}),
    "not json at all",
    line({"type": "assistant", "message": {"content": [{"type": "text", "text": "working"}]}}),
    line({"type": "result", "subtype": "success", "is_error": False, "result": "first reply"}),
    line({"type": "result", "subtype": "success", "is_error": False, "result": "Built 07: added hello.txt."}),
]


class ReadStream(unittest.TestCase):
    def test_final_reply_is_the_last_result_line(self):
        s = stream.read_stream(LINES)
        self.assertEqual(s.reply, "Built 07: added hello.txt.")
        self.assertFalse(s.is_error)
        self.assertEqual(s.session_id, "abc-1")

    def test_no_result_line_means_no_reply(self):
        s = stream.read_stream(LINES[:3])
        self.assertIsNone(s.reply)

    def test_error_result_is_an_error(self):
        s = stream.read_stream(LINES[:1] + [line({"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "boom"})])
        self.assertTrue(s.is_error)
        self.assertEqual(s.reply, "boom")


if __name__ == "__main__":
    unittest.main()
