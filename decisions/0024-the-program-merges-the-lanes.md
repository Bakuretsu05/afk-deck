# 0024: The program merges the lanes, with one merge session on a conflict

**Decided:** 2026-11-20, in the multilane discussion. Asked who merges and what a conflict does,
with the recommendation below: "use the skill /resolving-merge-conflicts for merge, then go with
your recommendation".

**What:** when every lane of a run has ended, the program merges each lane into the workspace's
main branch in lane order (a, b, c), running the workspace's check after each. A conflict, or a
check that fails after a merge, starts one **merge session**: a `claude -p` told to use the
`resolving-merge-conflicts` skill, which resolves each hunk from the tickets and commits behind it,
runs the check and commits the merge. If it fails too, the run stops on that lane with the conflict
named, and the tickets that wait for the merge do not start. Lanes do not merge while others run.

**Why:** the run stays unattended to the end, like the rest of the deck. One try then stop matches
the fix session (`decisions\0011`). Merging only when all lanes end keeps a running lane from
taking in another's work mid-ticket, where the deck's own lanes collided. With the split made at
ticket-writing time (`decisions\0023`) a conflict should be rare.

**Note:** the skill lives in the user's `~/.claude/skills`, so a `claude -p` on this PC has it. On
another PC the deck needs it installed; settings name it, so a missing skill is a setup check.
