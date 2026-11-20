# 0014: What a fix session leaves on record

**Decided:** 2026-11-20. Marvin: "rec".

**What:** the ticket's Status reads `built (unattended run, fixed by a fix session, <YYYY-MM-DD>)`
(`built, not reviewed (...)` with Review off); its Comments read "Fixed by a fix session: <the
failed check>; changed <files>; commit <hash>"; the commit subject is `Ticket <NN>, fix session:
<the failed check>`.

**Why:** a fixed ticket must be told apart from one built clean, in the ticket, in git and in the
summary, so Marvin clicks it with that in mind.
