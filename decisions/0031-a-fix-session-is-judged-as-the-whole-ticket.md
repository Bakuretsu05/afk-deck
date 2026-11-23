# 0031: A fix session is judged as the whole ticket

**Decided:** 2026-11-20, without Marvin (unattended run, ticket 12).

**What:** after a fix session, the checks run against the tree from before the ticket's first
session: a new commit on top of that head, the Status changed from what it was then, nothing left
uncommitted (files untracked before it ignored), no new failing item, and the fix session ended
cleanly. The fix session is a fresh `claude -p`, not the ticket's session resumed, and its prompt is
not `/implement`: it names the ticket file, the settings' rules line, the ticket's off ticks, each
failed check with what it saw, the end of the check's output, the ticket session's reply, and the
record it must leave (`0014`).

**Why:** the question a fix answers is "is this ticket built now", not "did the fix add a commit".
A first session that committed but forgot its Status passes once the fix sets it. A fresh session
reads only what failed, so it fixes that instead of building the ticket again.
