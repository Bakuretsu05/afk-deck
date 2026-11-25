import unittest

from deck import window
from deck.window import NONE, OPEN, OPEN_FOR, SILENT, Window, at_limit, one_line, phone_news

T0 = "2026-11-25T10:00:00+00:00"
T1 = "2026-11-25T10:05:00+00:00"
T2 = "2026-11-25T10:10:00+00:00"
AT = window.when(T1)


def events():
    return [
        {"t": T0, "event": "run started", "tickets": ["01", "02"]},
        {"t": T0, "event": "notice", "what": "limit", "text": "Usage limit", "ok": True},
        {"t": T1, "event": "notice", "what": "chrome", "text": "Paused: no Chrome for a", "ok": True},
        {"t": T1, "event": "notice due", "ticket": "02", "what": "second failure", "text": "Stopped: 02 failed"},
        {"t": T2, "event": "notice", "what": "finish", "ok": False, "error": "x"},
    ]


class PhoneNews(unittest.TestCase):
    def test_chrome_second_failure_and_finish_never_the_limit(self):
        news = phone_news(events(), 0)
        self.assertEqual([n["what"] for n in news], ["chrome", "second failure", "finish"])
        self.assertEqual(news[0]["text"], "Paused: no Chrome for a")
        self.assertEqual(news[1]["text"], "Stopped: 02 failed")

    def test_a_notice_with_no_text_gets_its_own_words(self):
        self.assertEqual(phone_news(events(), 0)[2]["text"], window.FALLBACK["finish"])

    def test_news_before_the_window_opened_is_old(self):
        self.assertEqual([n["what"] for n in phone_news(events(), window.when(T2))], ["finish"])


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


class TheWindow(unittest.TestCase):
    def test_none_until_a_look_then_open_then_none_again(self):
        clock = Clock(AT)
        w = Window(clock)
        self.assertEqual(w.status({})["status"], NONE)
        w.look([])
        self.assertEqual(w.status({})["status"], OPEN)
        clock.t += OPEN_FOR + 1
        self.assertEqual(w.status({})["status"], NONE)

    def test_each_piece_of_news_once(self):
        clock = Clock(AT - 1)
        w = Window(clock)
        self.assertEqual(w.look([]), [])  # opened before the CHROME pause
        clock.t = AT + 5
        self.assertEqual([n["what"] for n in w.look(events()[:4])], ["chrome", "second failure"])
        clock.t += 20
        self.assertEqual([n["what"] for n in w.look(events())], ["finish"])
        clock.t += 20
        self.assertEqual(w.look(events()), [])

    def test_a_window_opened_later_gets_no_old_news(self):
        clock = Clock(window.when(T2) + 60)
        self.assertEqual(Window(clock).look(events()), [])

    def test_a_window_back_after_a_gap_starts_again(self):
        clock = Clock(AT - 1)
        w = Window(clock)
        w.look([])
        clock.t = window.when(T2) + OPEN_FOR + 30  # closed, then a new window opens
        self.assertEqual(w.look(events()), [])

    def test_silent_at_the_limit(self):
        w = Window(Clock(AT))
        w.look([])
        waiting = {"tickets": [{"badge": "LIMIT", "limit": {"what": "limit"}}]}
        self.assertEqual(w.status(waiting)["status"], SILENT)
        offline = {"tickets": [{"badge": "LIMIT", "limit": {"what": "offline"}}]}
        self.assertEqual(w.status(offline)["status"], OPEN)


class AtLimit(unittest.TestCase):
    def test_a_full_window_of_this_account(self):
        s = {"account": "a", "usage": {"account": "a", "five_hour": {"percent": 100}, "seven_day": None},
             "tickets": []}
        self.assertTrue(at_limit(s))
        s["usage"]["account"] = "b"  # another account's numbers
        self.assertFalse(at_limit(s))
        s["usage"] = {"account": "a", "five_hour": {"percent": 40}, "seven_day": {"percent": 99}}
        self.assertFalse(at_limit(s))


class OneLine(unittest.TestCase):
    def state(self, **run):
        return {"workspace": "w", "running": False, "run": {"id": "r1", "finished": None, "stopped": None,
                                                           "carry": None, **run},
                "tickets": [{"number": "01", "badge": "BUILT", "in_run": True},
                            {"number": "02", "badge": "CHROME", "in_run": True},
                            {"number": "03", "badge": "LEFT OUT", "in_run": True}]}

    def test_paused_at_chrome(self):
        self.assertEqual(one_line(self.state(carry={"state": "CHROME"})),
                         "w: run r1 paused at CHROME, 1 of 2 built")

    def test_no_run(self):
        self.assertEqual(one_line({"workspace": "w", "run": None, "tickets": []}), "w: no run yet")


if __name__ == "__main__":
    unittest.main()
