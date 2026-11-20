# 0005: The program never switches Claude logins (refused)

**Asked for:** 2026-11-19, by Marvin: the run switching logins by itself when a limit hits.
**Decided:** not built. Kept on 2026-11-20: the switch stays his (`/login`).

**What instead:** the run follows whatever login is current. At a limit the page shows LIMIT with
the account and its reset time, and Windows shows a notice; Marvin switches with `/login` in any
Claude window, and the run carries on within a minute. Otherwise it waits for the reset.

**Why:** signing in as another person is account sharing, and a script rotating logins to run past
each account's limit gets round the limits, whoever owns the accounts. A person choosing to switch
is his own act; a program doing it on a schedule is circumvention.

**Measured:** on 2026-11-14 a run sat at the limit 2 h, then 1.7 h, before a switch, and followed
each switch within a minute. The notice exists to shorten that wait. A product would need the same
line.
