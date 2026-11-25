> *Written by AI, 2026-11-26, from Marvin's word ("for the open questions, solve them now"), on the
> README session's open question 1: Start shows under the Carry on banner.*

# 18: A stopped or paused run shows Carry on and New run, not Start

**Category:** enhancement
**Status:** built (2026-11-26)
**Blocked by:** 09, 11, 14
**Design:** `design.md`: The page (the run bar's one button), The seven states (Chrome missing,
Stopped, Finished); `decisions\0015`, `0032`; ticket 09's Comments, decided without Marvin 5.

## What to build

- While a run is stopped (Stop, a failure after its fix, a program that died) or paused for Chrome,
  the page shows that run: its banner with **Carry on** (or **Carry on from NN**), its tickets'
  badges, and their ticks locked. The Ready banner, **Start** and the This run panel are hidden.
- The stopped banner also has **New run**, as Finished has: it leaves the stopped run behind and
  shows the Ready screen with **Start**. So a run that can never pass is not a dead end.
- New run is remembered in the browser, as Finished's is. A run carried on again (from another
  browser) shows as running, and stopping again shows its banner again.

## Acceptance criteria

- [x] Clicked in Chrome: Stop shows "Stopped: Stop clicked" with **Carry on from NN** and **New
      run**, and no **Start**; New run shows the Ready screen with **Start N tickets**.
- [x] Clicked in Chrome: a Chrome pause shows **Carry on** and **New run**, and no **Start**.
- [x] Carry on from the stopped banner still builds the ticket.

## Comments

- **Built (2026-11-26, on main), `deck\page.html` only:** `stoppedView()` (a run not running, not
  finished, with something to carry on, and not left behind) hides the Ready banner and the This
  run panel, and shows the table as the run's own view with every tick and picker locked ("locked:
  stopped" for a waiting ticket's pickers). The Stopped and Chrome banners get **New run** (a
  `ghost` button beside Carry on), sharing `leaveRun()` with Finished's. The run bar hides for any
  run left behind; a left-behind run that runs again (Carry on from another browser) is forgotten,
  so its next stop shows again. A run with nothing to carry on still shows Start. No server change:
  Start was already allowed while stopped. 241 tests pass (the page has no unit tests).
- **Clicked in this PC's Chrome (`b93d2a26`), each state asserted from the page:**
  1. Real run of 02 (failed after its fix): "Stopped: 02 failed its checks ...", buttons
     `Carry on from 02`, `New run`; the Ready banner hidden, This run hidden, 0 enabled ticks. Before
     this ticket the Chrome pause and Stop screens had "N tickets ready" and **Start N tickets**
     under them (seen in the README walk earlier the same day). Carry on: "02 still fails ...",
     still stopped. New run: the run bar gone, **Start 9 tickets**, 30 enabled ticks, This run back.
  2. Stub, 01 with the stub browser missing: "Paused: no Chrome for account-a@example.invalid",
     buttons `Carry on`, `New run`, Browsers this PC has kept, 0 enabled ticks. With the browser
     listed, Carry on: 01 RUNNING.
  3. Stop on that 01: "Stopped: Stop clicked", `Carry on from 01`, `New run`, no Start. Carry on
     from 01: BUILT (2 sessions), Finished.
- **Decided without Marvin** (`decisions\0035`): New run on the stopped screen instead of only
  hiding Start, because a ticket that failed after its fix stays stopped through every Carry on and
  would leave no way to a new run; the label is Finished's "New run"; it is browser-only, as
  Finished's is; the ticks of a stopped run's waiting tickets are locked rather than changeable (the
  runner only takes tick changes while a run is going; changing that was left out, MVP).
- **Click:** `python\python.exe -B make-sample.py`, `.\afk-deck.bat out\sample-chrome-settings.json`,
  untick Build's column head, tick 01, Start: the Chrome banner has Carry on and New run and no Start
  under it. Click New run: the ticket list with Start.
