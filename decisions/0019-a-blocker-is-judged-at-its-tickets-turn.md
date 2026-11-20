# 0019: A ticket's blockers are judged when its turn comes

**Decided:** 2026-11-20, without Marvin, while building ticket 02.

**What:** just before a ticket would start, the program reads its blockers' Status lines as they are
then. Any blocker `held`, or skipped earlier in this run: the ticket is SKIPPED and the run goes on
(this wins over a blocker not built, since the ticket could not start either way). Otherwise, any
blocker not `done` or `built` (or missing): the run stops there, that ticket shows STOPPED with the
blocker named, and no session starts. Tickets earlier in the run have already been built.

**Why:** design.md says a ticket whose blockers are not built "stops the run before it starts". Read
as the ticket's start, a blocker built earlier in the same run counts, and the earlier tickets are
not thrown away for a problem further down the list. A skipped ticket skips its own dependants, so
nothing is started on top of work that was never done.
