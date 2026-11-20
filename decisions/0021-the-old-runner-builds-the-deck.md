# 0021: The old unattended runner builds the deck's tickets

**Decided:** 2026-11-20, after ticket 02. Marvin: "can we use the old afk setup to do this", then
"yes, go ahead, and i might switch accounts inbetween and/or half ticket".

**What:** `afk-build.ps1` is a copy of the workspace's old runner, pointed at this repo: its tickets,
its `unittest` run as the check (a new failing test, or no "Ran N tests" line, stops the run), and
`session-settings.json`. It builds the tickets one at a time in number order on `main`, unattended.
Each session takes its own recommendation where the record is silent and writes it as "decided
without Marvin (unattended run)". The three lanes (`decisions\0020`) stay made but unused.

**Why:** the deck cannot yet wait out a usage limit or follow a `/login` (tickets 07 to 10); the old
runner already does both, and a login switched mid-session carried on in every case seen (12
switches, 13 to 16 November). Number order meets every ticket's blockers. One at a time takes
about 3.3 hours, longer than three lanes, but needs no one between tickets; the lanes would need a
merge after each ticket, which the runner does not do.
