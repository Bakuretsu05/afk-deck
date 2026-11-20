# 0027: One lane clicks at a time; the lanes share one account's limit

**Decided:** 2026-11-20, in the multilane discussion. Asked whether lanes click in Chrome one at a
time or all at once, each in its own tab, with one at a time recommended: "rec".

**What:** a lane whose session reaches its clicks while another lane is clicking waits; its Now
building panel shows "Waiting for Chrome". The Chrome check runs once before Start, not per lane.
All lanes run on the one logged-in account: the page shows one Limit banner while any lane waits
on a limit, each lane waits and carries on by itself, and one `/login` frees them all.

**Why, measured:** every lane clicks in the same Chrome profile, so a session's clicks could land in
another's tab; a click pass takes a few minutes, so waiting costs little. At 10:52 on 2026-11-20
all three of the deck's own lanes hit the 5-hour limit together, and one `/login` carried all three
on within a minute, work kept.

**Decided without Marvin:** the limit and check part, from that run (a limit banner per lane would
repeat the same account three times). And how the turn is taken: the program cannot pause a
`claude -p` from outside, so a laned session runs the deck's `chrome-turn take <x>` before its first
Chrome call and `chrome-turn give <x>` after, and the program frees the turn when the session ends.
