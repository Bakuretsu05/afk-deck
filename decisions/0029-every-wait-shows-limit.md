# 0029: Every wait shows the LIMIT badge, with what it waits for

**Decided:** 2026-11-20, without Marvin (unattended run), while building ticket 08.

**What:** a ticket waiting for the network or for a new `/login` shows the LIMIT badge in the wait
color, with "now: no connection" or "now: login refused" under it. The banner names which wait it
is. Once the ticket carries on, its row keeps each kind of wait and the time it cost.

**Why:** the design's badge list has no other badge for a ticket that is paused but keeps its
session, and a new badge is a design change. All three waits look the same to Marvin: the work is
kept and the ticket carries on by itself.
