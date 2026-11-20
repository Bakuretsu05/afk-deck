# 0011: One fix session, then stop

**Decided:** 2026-11-20. Marvin: "q12 (A)".

**What:** a ticket that fails its checks gets one fix session, started by the program, under the
ticket's ticks. A second failure stops the run; Carry on then re-checks the ticket and stays stopped
if it still fails. The end-of-run click pass and Marvin's summary are sessions the program starts
too.

**Why:** the 2026-11-19 plan had a watching Claude window do the fixing. Putting it in the program
means a run never depends on a window staying open or on that window's account having usage left.
One try bounds the cost of a ticket that cannot be fixed unattended.
