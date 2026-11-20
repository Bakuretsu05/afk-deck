# 0010: Switching accounts with a ticket half built is fine

**Decided:** 2026-11-20. Marvin asked whether it is fine; the record answered yes.

**What:** when the login changes while a ticket is stopped at a limit, the same session carries on
under the new account (`claude --resume`), its work kept.

**Why, measured:** between 13 and 16 November an account was switched 12 times mid-ticket; each
carried on the same session, work kept, and none was lost.
