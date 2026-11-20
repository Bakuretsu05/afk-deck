# 0020: The build runs in up to three lanes at once

**Decided:** 2026-11-20, after ticket 02. Marvin, asked whether each parallel session may get its
own branch and worktree, three at once: "then go ahead".

**What:** while building the deck (not a rule for the deck's own runs, which stay one ticket at a
time), up to three sessions each build one ticket in their own git worktree and branch, with their
own sample workspace and their own port for the sample deck. Each merges `main` into its branch,
then `main` takes it as a fast-forward. A ticket is claimed on `main` before its session starts.

**Why, measured:** tickets 01 and 02 took about 14 minutes each, so the 14 left are about 3.3 hours
one at a time. Their blockers allow 7 to start at once after 02, and the longest chain is 5 deep,
so three lanes take about 1.2 to 1.5 hours. Sessions sharing one folder would collide: one port
for the sample deck, one sample workspace that `make-sample.py` wipes, and commits picking up
another session's half-made edits.
