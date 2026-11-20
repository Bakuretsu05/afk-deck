# 0006: Built fresh, around the needs, not the old scripts

**Decided:** 2026-11-20.

Marvin: "make sure it's a tool that manages tickets that runs between multiple claude accounts that
have the ability to carry on a build", and "we shouldn't build it around the old things, it should
be state of the art tool that is made based on our needs".

**What:** one Python program replaces the PowerShell runner, the progress script and its settings.
The old scripts are lessons only: the limit message is not always the last reply, a Cloudflare page
is the network and not the login, ticket numbers pass 99, a log reader can lock the writer.

**Why:** the old runner grew by patches across six rounds; carrying a half-built ticket across
accounts was its hardest part and is the tool's first job.
