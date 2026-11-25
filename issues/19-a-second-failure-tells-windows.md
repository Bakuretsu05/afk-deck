> *Written by AI, 2026-11-26, from Marvin's word ("for the open questions, solve them now"), on the
> README session's open question 2, found in ticket 16: the second failure's Windows notice is never
> sent.*

# 19: A second failure sends its Windows notice

**Category:** bug
**Status:** built (2026-11-26)
**Blocked by:** 06, 12
**Design:** `design.md`: Fixing ("A second failure stops the run (Windows notice)"), Notifications
(Windows: LIMIT, CHROME, a second failure, the finish).

## What to build

- When a ticket fails its checks after its fix session, the program sends the Windows notice
  "Stopped: <why>", as it does for a limit, a Chrome pause and the finish. The `notice due` event
  stays (the `/afk-deck` window reads it for the phone).

## Acceptance criteria

- [x] A unit test: a second failure calls the Windows notice with "second failure" and the stop's
      words; a ticket fixed by its fix session sends none.
- [x] On the sample, ticket 02 (made to fail twice) ends with a `notice` event for "second failure"
      in the run record, and the run bar reads "Windows told at <time>".

## Comments

- **Built (2026-11-26, on main):** `deck\runner.py` sends the Windows notice (`notice.send(run,
  "second failure", "Stopped: <why>")`) right after the `notice due` event, which stays for the
  phone. The Stopped banner's line now ends with "Windows told at <time>" when a notice went out at
  or after the stop (`deck\page.html`); `design.md` names "who was told" there, which ticket 09 left
  out. `tests\test_fix_session.py`: every FixFlow test stubs `notice.send` (before this, the tests
  could not have caught the missing call, and with it they would have shown real toasts); the second
  failure asserts the call, a fixed ticket asserts none. Red before the fix, 241 pass after.
- **Checked on the sample with real `claude`** (`out\sample-settings.json`, 02 alone, set to Haiku
  5.5 at low under Advanced): ticket session and fix session both FAILED (New commit, Status changed,
  Nothing uncommitted), the run stopped at 02:29:15, then `notice` "second failure" `ok: true` at
  02:29:16. Clicked in this PC's Chrome (`b93d2a26`): the banner read "0 of 1 built · Left 02 ·
  stopped 02:29 AM · Windows told at 02:29 AM". After Carry on re-checked it (still failing, a new
  stop time) the line drops "Windows told", since no notice followed that stop.
- **Decided without Marvin:** the phone keeps reading `notice due` (immediate, and the `/afk-deck`
  window's tests rest on it), so the record holds both events; the stopped line names only a notice
  at or after the stop, so an earlier limit or Chrome notice is not taken for this one.
- **Click:** `python\python.exe -B make-sample.py`, `.\afk-deck.bat out\sample-settings.json` (real
  sessions), untick Build's column head, tick 02, Start: within a minute a Windows notice "Stopped:
  02 failed its checks after its fix session: ..." and the banner's "Windows told at".
