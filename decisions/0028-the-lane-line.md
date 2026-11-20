# 0028: A ticket's lane is a `**Lane:**` line; a ticket without one runs after the merge

**Decided:** 2026-11-20, without Marvin, writing the multilane design into `design.md` (following
`decisions\0023` to `0027`).

**What:** a ticket names its lane with an optional `**Lane:** a` line (a, b or c, at most three
lanes). Each lane builds its tickets in number order, the lanes at once. A ticket with no Lane line
runs after the lanes are merged, on the workspace's main branch, one at a time in number order, as
every ticket did before lanes. A run whose tickets have no Lane line at all is a run without lanes.
A laned ticket's blockers must be in its own lane or already built; the Ready state's "blockers
built" tick checks this before Start.

A ticket that fails twice stops its own lane; the other lanes go on to their end, and the merge
waits until Carry on has finished the stopped lane. Stop stops every lane.

**Why:** this is the shape the deck's own build used (lanes for the groups, the tickets needing
several lanes after the merge), and with no Lane lines nothing changes, so a workspace written
before lanes runs as before. Letting the other lanes finish keeps their work instead of throwing
away a ticket's progress for a problem elsewhere, as `decisions\0019` did for a blocker.
