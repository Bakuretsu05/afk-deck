# 0026: A lane is a worktree beside the workspace, sharing its big ignored folders

**Decided:** 2026-11-20, in the multilane discussion. Asked how each lane gets its own copy of the
workspace, with the recommendation below: "go with it".

**What:** the program makes one git worktree per lane beside the workspace
(`<workspace>-lanes\<x>`, branch `lane-<x>`). The settings entry lists the ignored folders a lane
shares with the workspace through a junction instead of a copy; everything else ignored (its `out\`)
is the lane's own. Each lane gets its own app port, the workspace's port plus 2, 3, 4 for lanes a,
b, c (the deck has the workspace's port plus 1), and the session's prompt names it.

**Why, measured:** a worktree carries only the tracked files (355 in the first workspace); its
ignored data folder is about 6 GB in 31,590 files, too big to copy per lane. No tracked code there
fixes the app's port, so a port per lane works. The deck's own build ran three lanes this way
(`decisions\0020`).

**Not yet measured:** whether that workspace's check or app writes into the shared data folder. If
it does, lanes would collide there; the first lane run on it shows it, and until it is fixed that
workspace runs one lane.
