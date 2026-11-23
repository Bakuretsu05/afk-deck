# 0032: A pause for Chrome stops the run, and Carry on checks again

**Decided:** 2026-11-23, without Marvin, while building ticket 11.

**What:** when the Chrome check finds none of this PC's browsers, the ticket shows CHROME, a Windows
notice goes out, and the run stops with "no Chrome for <account>". The page shows the Chrome banner
in the wait color with **Carry on**, and the Browsers this PC has panel. Carry on runs the check
again: still none, it stays paused; a browser found, the ticket starts (or, paused mid-ticket, is
re-checked and its session carries on), and the run goes on. A workspace whose settings name no
`browsers` never runs the check.

**Why:** a stopped run already has Carry on (ticket 09), which re-checks the tree and resumes the
session; a run kept waiting would need a second way to do the same. Nothing runs while it waits, so
the design's **Stop** on this screen has nothing left to stop. A workspace with no browsers named
cannot pass the check, so checking it would pause every run.
