# 0033: Skipped clicks are a line in the ticket's Comments; the click pass never pauses the run

**Decided:** 2026-11-23, without Marvin, while building ticket 14.

**What:** in a workspace that names its browsers, a ticket session with Clicks on is told: if no
browser answers, skip the clicks, write `Clicks skipped: <reason>` under the ticket's Comments, and go
on. After the last ticket the program reads each built ticket's Comments; any with that line and no
`Click pass:` line goes to the one click pass, which writes `Click pass: <what it saw>` under each.
If the Chrome check before the click pass finds no browser, the pass is skipped and recorded, and the
run still finishes: the summary says which clicks are still skipped.

**Why:** the ticket file is where the session already writes its results and where Marvin reads
them, so the program needs no second channel to learn a click was skipped. A pause at the very end,
with every ticket built, would hold back the summary and the finish notice for clicks Marvin checks
by hand anyway before he marks a ticket done.
