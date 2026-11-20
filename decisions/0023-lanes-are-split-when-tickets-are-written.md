# 0023: A run's lanes are split when the tickets are written, not by the deck

**Decided:** 2026-11-20, in the multilane discussion. Marvin: "i think the multilane build split
should be decided not by the afk deck itself, but when the tickets itself was written".

**What:** the deck does not work out which tickets build in parallel. Whoever writes the tickets
(a ticket-writing session, on Marvin's word) puts each one in a lane with a line in the ticket file,
and the deck builds each lane as written. The shape of that line, and what a ticket without one
does, are settled in `design.md` once the discussion ends.

**Why:** the writer knows what each ticket changes, so it can keep tickets that touch the same
files in one lane. The merge was the measured cost of lanes while building the deck (nearly every
ticket changed the same page and runner); a split made with that in mind makes it cheap, which the
deck could only guess at from the Blocked by lines. The split is also in the files, where Marvin
can read and change it before Start.
