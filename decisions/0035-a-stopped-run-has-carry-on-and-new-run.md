# 0035: A stopped run shows Carry on and New run; Start waits for New run

**Decided:** 2026-11-26, building ticket 18. Asked whether Start should leave the Stopped screen
(recommended: hide it until the run ends), Marvin: "for the open questions, solve them now". The
shape below was decided without him, because a stopped run may never end.

**What:** while a run is stopped or paused for Chrome, the run bar has **Carry on** (or **Carry on
from NN**) and **New run**. The Ready banner, **Start** and the This run panel are hidden, and the
table shows that run's tickets with their ticks and picks locked ("locked: stopped" for a waiting
one). **New run** leaves the run behind and shows the Ready screen with **Start**, as Finished's New
run does; it is remembered in the browser only, and forgotten once that run is running again. This
replaces ticket 09's choice to keep Start under the Stopped banner. The stopped line also names a
Windows notice sent at or after the stop ("Windows told at").

**Why:** under the Stopped banner, Start and the table's ticks planned a different run from the one
Carry on finishes, on one screen. Hiding Start alone would trap a run whose ticket failed after its
fix: Carry on re-checks it and it stays stopped. New run is the deliberate way out, and it is the
same control Finished already has.
