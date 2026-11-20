# 0021: The old unattended runner builds the deck's tickets, in lanes

**Decided:** 2026-11-20, after ticket 02. Marvin: "can we use the old afk setup to do this" (the
lanes of `decisions\0020`), then "yes, go ahead, and i might switch accounts inbetween and/or half
ticket". Corrected the same morning, when it was running one ticket at a time: "i thought it's fixed
and we are running lanes?"

**What:** `afk-build.ps1` is a copy of the workspace's old runner, pointed at the repo it sits in:
its tickets, its `unittest` run as the check (a new failing test, or no "Ran N tests" line, stops
the run), and `session-settings.json`. One runner per lane builds a group of tickets whose blockers
are inside the group or already built, one at a time, unattended; its sessions commit on the lane's
branch and never merge. Each session takes its own recommendation where the record is silent and
writes it as "decided without Marvin (unattended run)". When every lane has ended the lanes are
merged into `main` (conflicts resolved there), and the tickets that need several lanes run after.

**Why:** the deck cannot yet wait out a usage limit or follow a `/login` (tickets 07 to 10); the old
runner already does both, and a login switched mid-session carried on in every case seen (12
switches, 13 to 16 November). Lanes in parallel cut about 2.5 hours one at a time to about 1.5. The
cost is the merge at the end: most tickets change the same page and runner.
