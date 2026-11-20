# 0008: Its own repo, one workspace for now

**Decided:** 2026-11-20.

Marvin: "we can do (A) for now, we will expand it in the future for general use. so let's build
this on another folder so it has its own repo".

**What:** the deck lives in its own folder and local git repo, with its own Python and Flask. One
settings entry names the workspace it serves: the repo, its tickets folder, its check and the rules
its sessions read. General use later means more entries, so no workspace is named in the code. Its
own build tickets are numbered from 01 in its own repo.

**Why:** the tool is meant to outlive its first workspace and become general; keeping it apart
keeps that workspace's history clean and the tool's lessons together.
