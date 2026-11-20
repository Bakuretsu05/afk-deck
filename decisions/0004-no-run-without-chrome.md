# 0004: No run starts or carries on without Chrome

**Decided:** 2026-11-19.

Marvin: "(C), we will not start or continue a run if the chrome is not connected yet".

**What:** before Start, and before each ticket with Clicks on, a short session lists the connected
browsers. If neither of this PC's Chrome profiles is listed, the run pauses (CHROME), says so, and
waits for Carry on. A browser lost mid-ticket: the session skips its clicks with the reason and the
end-of-run click pass does them. Another machine's browser is never used.

**Why:** the Chrome extension is tied to one Claude account (field notes, 2026-11-20), so a switch
of account can leave a run with no browser. A run that cannot click would mark screens checked that
were not.
