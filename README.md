# AFK Deck

AFK Deck builds a git repo's tickets while you are away. You tick the tickets on a page and click
Start. One Python program then builds each ticket in a fresh `claude -p` session and checks it. A
ticket that fails its checks gets one fix session. Usage limits are waited out, and a `/login` to
another account carries the run on. The page at `http://127.0.0.1:8766` shows all of it. Windows only.

The full design is `design.md`; the reasons are in `decisions\`. Lanes (a, b, c) and the `shared`
key are designed there but not built: the program builds one ticket at a time.

## Which part you need

- **Setting the deck up on a PC:** [Set up once](#set-up-once).
- **Pointing it at a repo** (a **workspace**): [The settings](#the-settings), then [Tickets](#tickets).
- **Writing a workspace's tickets or the rules its sessions read:** [Tickets](#tickets) and
  [What a session must leave](#what-a-session-must-leave).
- **Running a run:** [A run](#a-run) and [When it waits](#when-it-waits).
- **Trying it without a real repo:** [Try it on the sample](#try-it-on-the-sample).

## Set up once

Run these in the deck's folder. Each step is done when it prints what it names.

1. **Claude Code** is installed at `%USERPROFILE%\.local\bin\claude.exe` (the deck starts that one)
   and logged in. The account has the skills `implement` and `code-review`, in
   `%USERPROFILE%\.claude\skills\` or the workspace's `.claude\skills\`: every session's prompt
   starts with `/implement`, and Review runs `/code-review`.
2. **The deck's Python** (embeddable Python with Flask, in `python\`, out of git; needs the internet
   once): `powershell -NoProfile -ExecutionPolicy Bypass -File make-python.ps1`. Prints
   `python\ ready: Python 3.13.14, <N> files`.
3. **The settings:** write the workspace's entry in `deck-settings.json` ([The settings](#the-settings)).
   `python\python.exe -B -m deck --port` prints its port (8766) rather than an error.
4. **Chrome,** for tickets with Clicks on: Chrome with the Claude extension connected, on the account
   Claude Code is logged in with. In a Claude Code session, `list_connected_browsers` gives each
   connected browser's `deviceId`; put this PC's in `browsers`. A browser on another machine is never
   used.
5. **Optional, the `/afk-deck` window:**
   `powershell -NoProfile -ExecutionPolicy Bypass -File install-skill.ps1`. Prints
   `Installed /afk-deck to ...`. Run it again after the deck moves.
6. **The tests:** `python\python.exe -B -m unittest` ends with `OK` (241 tests on 2026-11-26).

## The settings

`deck-settings.json` holds `{"workspaces": [ ... ]}`. The program reads the first entry only. For
another settings file, give its path to `afk-deck.bat`.

```json
{
  "workspaces": [
    {
      "name": "my-repo",
      "repo": "C:\\work\\my-repo",
      "tickets": "docs\\issues",
      "check": {
        "command": ["python", "-B", "check.py"],
        "failing": "^Row (\\d+),",
        "summary": "samples answer"
      },
      "rules": "Read docs\\agents.md first.",
      "browsers": ["<this PC's Chrome deviceId>"],
      "model": {"model": "claude-opus-5-5", "effort": "medium"}
    }
  ]
}
```

| Key | What it holds |
| --- | --- |
| `name` | The workspace's name, shown in the page's header. |
| `repo` | The workspace's git repo, an absolute path. Sessions and the check run there. |
| `tickets` | The tickets folder, relative to `repo`. |
| `check.command` | The workspace's check: the program, then its arguments. Run at the repo root at Start (the **baseline**) and after each ticket. A relative program that exists in `repo` runs from there. Its exit code is ignored. |
| `check.failing` | A regex. Each output line it matches is a failing item, named by its first group (the whole line without one). |
| `check.summary` | A regex for the check's summary line. Output with no such line fails the ticket (a crashed check prints none). |
| `rules` | One line added to every session's prompt, usually "Read <file> first": the workspace's rules for unattended sessions. |
| `browsers` | This PC's Chrome `deviceId`s. Empty or missing: the deck never runs its Chrome check. |
| `model` | The run's default model and effort. The page's Default pickers write it. Missing: Opus 5.5 at medium. Models: `claude-opus-5-5`, `claude-sonnet-5-5`, `claude-haiku-5-5`, `claude-fable-5-2`. Efforts: `low`, `medium`, `high`, `xhigh`, `max`. |
| `port` | The page's port. Missing: 8766. |
| `records` | The git repo where the summary session commits the run's field notes. Missing: this repo. |

`claude`, `chrome_check` and `login` swap in test stand-ins; `make-sample.py` writes them.

## Tickets

A ticket is a file `NN-slug.md` (two or three digits) in the tickets folder. The deck reads these
lines above the ticket's first `## ` heading:

```markdown
# 07: Add the export button

**Status:** ready-for-agent
**Blocked by:** 05, 06
```

- **Ready** is a Status of exactly `ready-for-agent`. Only a ready ticket can be ticked to build.
- A run builds its tickets in number order (99 before 100).
- At its turn, a ticket starts when each blocker's Status starts with `done` or `built`. A blocker
  that is `held`, or SKIPPED in this run, makes it SKIPPED. Any other blocker stops the run.
- Everything from the first `## ` heading on (what to build, Comments) is for the session.

## What a session must leave

A session builds one ticket in the workspace under `session-settings.json`: Read, Glob, Grep, Edit,
Write, PowerShell, Skill, Agent and Chrome are allowed; AskUserQuestion, `git push`, `reset --hard`,
`rebase`, `clean`, `commit --amend`, `branch -D`, `checkout -b` and `switch` are denied. Bash is not
on the list, so shell work goes through PowerShell.

**Its prompt** is `/implement <tickets>\<file>`, the `rules` line, and one line per tick that is off:

- Review off: "Review is off for this ticket: no /code-review; the Status says `built, not reviewed`"
- Clicks off: "Clicks are off for this ticket: no browser; write `not clicked (switched off)` under
  Comments"
- Clicks on, with `browsers` set: "If no browser answers when you need one, skip the clicks, write
  `Clicks skipped: <reason>` under the ticket's Comments, and go on: the run's click pass does them"

**The checks,** run when the session ends. All five pass, or the ticket fails:

1. **Session ended cleanly:** exit 0 and a final reply that is not an error.
2. **New commit:** a new commit on top of the one before the session.
3. **Status changed:** the ticket's Status line differs, for example `**Status:** built (2026-11-26)`.
4. **Nothing uncommitted:** files untracked before the run are ignored.
5. **Workspace check:** no failing item that was not failing at the baseline, and a summary line.

The badge then reads from the new Status: `built` is BUILT; `built, not reviewed` is BUILT, NO
REVIEW; `held ...` is HELD (for a choice only you can make). The workspace's rules should tell a
session how to set its Status and commit, so it can meet the checks.

## A run

1. **Start the program:** `.\afk-deck.bat` in the deck's folder (or double-click it), or
   `.\afk-deck.bat <settings file>`. It starts the program hidden (closing the window never stops
   it) and opens the page in your default browser. Already up, it only opens the page. The page
   shows "N tickets ready".
2. **Choose:** each ready ticket has **Build**, **Review** (`/code-review`) and **Clicks** (the
   browser check) ticks, all on; a column's head tick sets the whole column. **Advanced** opens the
   ticket's own **Model** and **Effort**, each "Default" until set. In **This run**,
   **Default model** and **Default effort** write the settings and count from the next run. The
   button reads "Start N tickets".
3. **Start N tickets.** The run bar shows "N of M built" and **Stop**. **Now building** shows the
   running ticket's stages (Reading, Building, Reviewing, Clicking, Committing, Checks) and its
   latest tool line; **Latest reply** has **Open in full**. **Save note** keeps a note in the run
   record. A waiting ticket's ticks and Advanced still change; a started one's are locked.
4. **A failed ticket** gets one fix session: "Fixing NN: its checks failed", "fix 1 of 1". If the
   fix fails too, the run stops.
5. **Stop** ends the running session and keeps its work. The page shows "Stopped: <why>",
   **Carry on from NN** and **New run**, with the run's ticks locked. Carry on re-checks that ticket
   and carries its session on (`--resume`) if it was mid-work; a ticket that failed after its fix
   stays stopped. **New run** leaves the stopped run behind and shows the ticket list with Start.
6. **The end:** a click pass, if any ticket skipped its clicks, then a summary session. The page
   shows "Finished: N of M built" and **Summary for you** with **Open in full**. **New run** goes
   back to the ticket list.

Windows stays awake while a run lasts. A Windows notice goes out at a usage limit, a Chrome pause, a
second failure and the finish.

## When it waits

| The page shows | What to do |
| --- | --- |
| LIMIT, "Usage limit on <account>" and a countdown | `/login` to another account in any Claude window: the ticket carries on within a minute, same session, work kept. Or nothing: it carries on 3 minutes after the reset. |
| LIMIT, "now: login refused", "Login refused on <account>" | `/login` in any Claude window. It looks each minute for up to 12 hours, then stops. |
| LIMIT, "now: no connection", "No connection" | Nothing. It tries again every 10 minutes for up to 3 hours, then stops. |
| CHROME, "Paused: no Chrome for <account>" | Open that account's Chrome window with the Claude extension connected, then **Carry on**. Or **New run** to leave the run. |
| STOPPED, "Ran too long" or "Interrupted too often" | The ticket took 8 hours, or 30 carry-ons. Read its reply; **Carry on from NN** re-checks it first. |
| The page does not load | The program died. Run `.\afk-deck.bat` again: a session still running is taken back; otherwise "Stopped: the program stopped at <time>" and **Carry on**. Its output is in `runs\program.log`. |

The deck never switches logins itself: the account is always yours to change.

**To end the program,** end `pythonw.exe` in Task Manager; there is no button. A session still
running lives on, and the next start takes it back. A second `afk-deck.bat` with another settings
file only opens the page while one is up, so end the program first.

## After a run

- **Summary:** `runs\<run>\summary.md`, also under Summary for you (**Open in full**).
- **Field notes:** `field-notes\<date>-run-<HHMM>.md` in the `records` repo, committed: every stop,
  pause, wait and fix, the time each cost, and what a product would need instead.
- **Each ticket's Comments:** what its session built and decided.
- **Done is yours:** sessions set `built`; you mark a ticket `done` after clicking it yourself.

## The `/afk-deck` window (optional)

After `install-skill.ps1`, open a Claude window in the workspace and type `/afk-deck` (or
`/afk-deck <settings file>`, relative to the deck's folder). It opens the page, starting the program
if it is down, then looks every 20 seconds: the header's **Phone** reads `/afk-deck open`. It pushes
a Chrome pause, a second failure and the finish to your phone (while Remote Control is connected in
that window and the account has usage left), restarts the program if it died, and answers questions
about the run from the run record. The run never depends on it; closing it stops nothing.

## Try it on the sample

`python\python.exe -B make-sample.py` makes `out\sample-workspace` (a small git repo with nine
tickets), `out\sample-records` (where its field notes go) and these settings files:

| Settings | Its sessions |
| --- | --- |
| `out\sample-settings.json` | Real `claude` sessions (they use your usage). |
| `out\sample-chrome-settings.json` | A stub that builds at once. Its Chrome check lists `out\stub-browsers.json`, at first only another machine's browser. |
| `out\sample-limit-settings.json` | A stub that hits a usage limit. Its login is `out\login\.claude.json`, a test copy. |
| `out\sample-offline-settings.json` | A stub that loses its connection once (it carries on 10 minutes later). |
| `out\sample-login-settings.json` | A stub whose login is refused once. |

The tickets: 01, 03 and 99 build cleanly; 02 fails, and its fix fails too; 06 is fixed by its fix
session; 04 holds itself, so 05 is SKIPPED; 100 waits on 99; 101 waits on 02.

A walk through, checked on 2026-11-26:

1. `python\python.exe -B make-sample.py`, then `.\afk-deck.bat out\sample-chrome-settings.json`.
   If the page shows an earlier run, click **New run**.
2. Untick Build's column head, tick 01, **Start 1 ticket**: "Paused: no Chrome for
   account-a@example.invalid".
3. Write `[{"deviceId": "11111111-aaaa-4aaa-8aaa-111111111111", "name": "Browser 1"}]` to
   `out\stub-browsers.json` and click **Carry on**: "Finished: 1 of 1 built" within half a minute,
   "Clicks skipped then done: 01".
4. Write `20` to `out\stub-slow.txt` (it slows the stub's builds to 20 s). **New run**, tick 03
   only, Start, then **Stop**: "Stopped: Stop clicked". **Carry on from 03**: 03 BUILT. Delete
   `out\stub-slow.txt`.
5. End the program, run `.\afk-deck.bat out\sample-limit-settings.json`, **New run**, tick 99 only,
   Start: "Usage limit on account-a@example.invalid". Change the email in `out\login\.claude.json`:
   99 is BUILT within a minute.

## Files

| Path | What it holds |
| --- | --- |
| `design.md` | The program and the page in full. A change of scope goes here first. |
| `decisions\` | One file per choice and its reason. |
| `runs\<YYYY-MM-DD_HHMM>\` | A run's record, out of git: `events.jsonl` (every event with its time), each session's stream, reply and check output, and `summary.md`. |
| `runs\program.log` | The hidden program's output. |
| `field-notes\` | One entry per run. They name no project, customer, ticket title or account email, since they may ship with the deck. |
| `session-settings.json` | The permissions every session runs under. |
| `deck\`, `tests\` | The program and its tests. |
| `skill\afk-deck\` | The `/afk-deck` skill's source. |

## Starting `claude` by hand

The deck starts each session with `AI_AGENT`, `__PM_AI_MONITORED`, `CLAUDECODE`, `CLAUDE_CODE_*` and
`CLAUDE_PID` cleared from its environment and stdin from an empty file. On a PC with app control,
start `claude -p` from inside a Claude session the same way, or it may be denied with a popup.

## Building the deck itself

The deck's own tickets are in `issues\`, and `CLAUDE.md` says how they are built (`afk-build.ps1`,
the lanes). None of that is needed to use the deck.
