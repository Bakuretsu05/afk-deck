# AFK Deck (`afk-deck`)

Assistant for **Marvin**, who builds this tool for his own use. He is the acceptance gate on
everything, before and during, not after.

## What we are building

**AFK Deck**: one Python program that builds a workspace's tickets unattended, each in a fresh
`claude -p` session, checks each one, serves a page on `127.0.0.1:8766`, and carries a half-built
ticket across Claude accounts. **`design.md` is the page and the program**; read it before any
ticket. Its design is settled (grilled 2026-11-19 and 2026-11-20, canvas accepted as drawn): build
it, never re-ask it. A scope change goes through `design.md` first, on Marvin's word.

For now it serves one workspace, `DEVT-Data-Hub` (one settings entry). General use later means more
entries, so nothing in the code names that workspace: it comes from settings.

## Read-only paths

**Never write, edit, move, rename or delete anything under:**

- `C:\Users\Marvin.Chandra\Desktop\DEVT-Data-Hub` (the workspace the deck serves)
- `K:\` (the network drive)
- `C:\Users\Marvin.Chandra\Desktop\data-integrity-ws\platforms\`
- `C:\Users\Marvin.Chandra\Desktop\DEVT-Data-Hub-WS` (the frozen workspace; its
  `.scratch\02-data-lake\logs\` holds 22 past runs, the evidence for the build)

Read them freely. `.claude\settings.json` denies the file tools there; the guardrail for shell
commands is you. A ticket that needs a change in `DEVT-Data-Hub` writes it under its Comments for
Marvin.

**The deck's own sessions are the exception:** a `claude -p` the program starts builds tickets in
the workspace its settings name. While building the deck, test against a sample workspace (a small
git repo the tests make in `out\`), never `DEVT-Data-Hub`. The first run there is Marvin's Start.

## Folder map

- `design.md`: the program and the page. The canvas
  (https://claude.ai/artifact/AUgsLQK28KMCRj2Np1B23a, 7 artboards) is its picture; `claude -p` has
  no Artifact tool, so a build session reads `design.md`, which names what each artboard shows.
- `issues\`: the build's tickets, `NN-slug.md` from 01, worked in number order.
- `decisions\`: one short file per choice, with Marvin's words and the reason.
- `field-notes\`: one entry per run, what got in the way and what a product would need instead.
- `runs\`: the run record, every event with its time, written by the program. **Out of git**: it
  holds ticket titles and replies.
- `python\`: the deck's own Python with Flask, built by `make-python.ps1`, out of git.
- `out\`: anything a test or a check makes, out of git.

## The records travel with the product

`decisions\` and `field-notes\` may ship with AFK Deck one day. **They name no SHL data:** no project
names, customers, Bailey facts, ticket titles or account emails. Write the shape: "a ticket's checks
failed on a test row", "account A, account B". Ticket numbers and times are fine.

## Working conventions

- **No em dashes** in anything written. Commas, colons, parentheses. En dashes in ranges are fine.
- **Verdict first, short reports:** did it work in one line, the one or two numbers that matter,
  then numbered open questions, in about 15 lines. The long version goes in the ticket.
- **Plain words:** state the concrete choice before naming anything; define a new word the first
  time. He attacks the premise before he picks an option, so measure every fact a question rests
  on.
- **One question at a time,** in plain text with a recommendation (he cancels the question tool).
- **Check the record before asking.** His answers are in `decisions\`, tickets' Comments and
  `design.md`, in his words; an answer on record is the approval. Never ask for a rubber stamp.
- **Think of everything yourself:** find the facts, decide, and name only the two or three choices
  most worth his correction. A choice made without him is written "decided without Marvin" in the
  ticket's Comments (and a `decisions\` file if it shapes the product).
- **One feature per problem:** symptoms he lists together are separate tickets.
- **MVP for the build:** the smallest thing that runs end to end.
- **Screens:** controls look like controls, facts appear as numbers or badges, no explanatory
  paragraphs, labels say what happens. A screen is verified by clicking it in Chrome, and a check
  must be able to fail: the state it asserts differs from the state before the click.
- **Tests:** stdlib `unittest` for the logic that reads things (a session's stream, a limit
  message, a ticket file), on made-up samples, never copies of real logs. Everything else is proved
  by a real run on the sample workspace and clicking the page.

## Sessions

- **New session per ticket.** Answers he gives ahead go into that ticket's `## Comments` ("not yet
  resolved") and nothing more; end by giving him the next session's prompt.
- **"Hand off" means `/handoff`.** Builder agents only when he names them.
- **Closing a ticket:** `**Status:** built (<YYYY-MM-DD>)` and a Comments entry (what was built,
  what was decided without him, what he should click). He marks `done` after clicking it himself.
- **Git is local only.** No remote, no push, no branches unless he asks (the lanes' `lane-a`,
  `lane-b`, `lane-c` are his ask). Commit before any irreversible act.

## Unattended build

`afk-build.ps1` (a copy of the hub's old `afk.ps1`, `decisions\0021`) builds tickets one at a time
in this folder on `main`, each in a fresh `claude -p`, and checks each (commit, Status, nothing
uncommitted, no new failing test). Watch it with `afk-build-progress.ps1`; its logs are in
`out\afk-build\`. Marvin may `/login` to another account at any time, mid-ticket included: the
session carries on, and a limit wait carries on at once on the new account. It also runs in a lane
(`afk-build.ps1 -Detach -Lane <x> -Tickets ...` from the lane's folder): its sessions commit on
`lane-<x>` and never merge or claim; the lanes are merged into `main` once all have ended. No other
session works in a folder a runner is using.

## Parallel lanes

Up to three sessions build tickets at once, each in its own lane (`decisions\0020`): a git worktree
at `C:\Users\Marvin.Chandra\Desktop\afk-deck-lanes\<a|b|c>` on branch `lane-<a|b|c>`, made or
refreshed by `make-lane.ps1 <a|b|c>`. A lane has its own `out\` and `runs\`, shares the main
folder's `python\`, and its sample deck runs on its own port (a 8767, b 8768, c 8769), started with
`afk-deck.bat out\sample-settings.json` from the lane folder. Never start a deck on another lane's
port or touch another lane's folder. Nobody works in the main folder while lanes run; it only takes
merges and claims.

- **Claimed:** a ticket a lane is building has `**Status:** in progress (lane <x>)` on `main`.
- **Closing,** after the ticket's own close in the lane: commit on `lane-<x>`; `git merge main` in
  the lane (resolve any conflict, run the tests again, click again if `page.html` conflicted, commit);
  then `git -C C:\Users\Marvin.Chandra\Desktop\afk-deck merge --ff-only lane-<x>`. Refused because
  `main` moved: merge `main` again and repeat.
- **The next prompt:** in the main folder, the lowest-numbered `ready-for-agent` ticket whose blockers
  are all `built` or `done` on `main`. Claim it there (Status `in progress (lane <x>)`, commit by
  path, `git commit -F`), `git merge main` in the lane, and give its prompt for the same lane. None
  free: say which claimed ticket it waits for.

## This PC

- **Python:** `python\python.exe -B` (embeddable, no `.venv`, `PYTHONPATH` ignored). No `python\`:
  run `make-python.ps1`.
- **Commit messages go through a file:** write it with the Write tool, then `git commit -F <file>`.
  `-m` with a double quote breaks in Windows PowerShell 5.1, and `Out-File`/`Set-Content -Encoding
  utf8` put a byte-order mark in the subject. Check `git log` after.
- **Parallel sessions share the repo:** `git status` and `git log -5` right before committing; add
  your own files by path, never `git add -A`.
- **Starting `claude`** from a session or the program: clear `AI_AGENT`, `__PM_AI_MONITORED` and the
  `CLAUDECODE` / `CLAUDE_CODE_*` / `CLAUDE_PID` markers in the child's environment and give it stdin
  from an empty file. Otherwise SHL's app control denies it (exit 400, a popup on Marvin's screen).
  IT allows this. Don't retry blindly: each denial pops a window.
- **Chrome:** call `list_connected_browsers` first. Each Claude account sees only its own Chrome
  profile; this PC's two are `bee0db11-9761-46a1-ab01-bacd73925b4b` and
  `b93d2a26-02a3-432a-88bc-0265c56421b9`. Any other browser is another machine's: never use it.
  Neither listed: skip the click check and write the real reason in the ticket.
- **Memory:** auto memory is on and shared by every account on this PC. Lasting rules go here.
