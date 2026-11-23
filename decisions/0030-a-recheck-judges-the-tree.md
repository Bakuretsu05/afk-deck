# 0030: A re-check judges the tree, not the stopped session

**Decided:** 2026-11-20, without Marvin (unattended run, ticket 09).

**What:** Carry on re-checks a stopped ticket with four of the five checks: a new commit on top of
the commit from before its first session, its Status changed, nothing uncommitted (files untracked
before it ignored), and no new failing item in the workspace's check. "The session ended cleanly" is
left out, because Stop is what ended it. A ticket that FAILED and whose session did not end cleanly
keeps that failure, as no session has run since.

**Why:** the point of re-checking first (`0015`) is that a ticket finished just before Stop is not
built twice. Its session was killed before its final reply, so it can never pass "ended cleanly".
