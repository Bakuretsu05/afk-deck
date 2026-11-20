# AFK Deck: the design

**In one line:** Marvin ticks the tickets he wants built and clicks Start; one Python program builds
them in up to three lanes at once, each ticket in a fresh `claude -p` session, checks each, fixes a
failure once, waits out usage limits and follows him across Claude accounts, and shows all of it on
one page.

Settled in two grills (2026-11-19, the command center; 2026-11-20, AFK Deck, which holds where they
differ) and on the canvas https://claude.ai/artifact/AUgsLQK28KMCRj2Np1B23a, accepted as drawn.
Lanes added in the multilane discussion (2026-11-20, `decisions\0023` to `0028`). The reasons
are in `decisions\`. This page changes only on Marvin's word.

## The words

- **Workspace:** a git repo whose tickets the deck builds. For now one: `DEVT-Data-Hub`.
- **Ticket:** a file `NN-slug.md` (two or three digits) in the workspace's tickets folder, with a
  `# NN: title` line, a `**Status:**` line, an optional `**Blocked by:**` line and an optional
  `**Lane:**` line.
- **Ready:** Status `ready-for-agent`.
- **Lane:** a, b or c, written in a ticket by whoever writes the tickets, never chosen by the
  program. A lane is a git worktree beside the workspace on branch `lane-<x>`, building its tickets
  one at a time in number order; the lanes run at once.
- **Run:** the tickets Marvin started together: each lane's, then the **merge** (each lane into the
  workspace's main branch, in lane order), then the tickets with no Lane line, one at a time in
  number order. With no Lane lines a run is those last only.
- **Session:** one `claude -p` process. A ticket may take several (a limit, a lost connection, Stop
  and Carry on all continue the same session with `--resume`), plus at most one **fix session**.
- **Ticks:** per ticket, **Build** (in the run or left out), **Review** (`/code-review`) and
  **Clicks** (the browser check). The workspace's check (`hub test`) always runs.
- **Model:** the model and effort a ticket's sessions run on. The run's **default** (Opus 5.5 at
  medium unless changed), or, as an **advanced option** per ticket, its own.
- **Checks:** what the program verifies after a ticket's session ends (below).
- **Run record:** every event of every run, with its time, written by the program, out of git.

## The program

One Python program (the deck's own embeddable Python with Flask, `make-python.ps1`). It holds the
ticket list, starts each session, runs the checks, serves the page on `127.0.0.1:8766` only (8765 is
the hub app's), sends the Windows notices and writes the run record. `afk-deck.bat` starts it
detached and hidden, so closing a terminal or a Claude window never stops it, and opens the page; a
second start finds the port taken and only opens the page.

### Settings

`deck-settings.json`, one entry per workspace (one for now):

| Key | `DEVT-Data-Hub`'s value |
| --- | --- |
| `repo` | `C:\Users\Marvin.Chandra\Desktop\DEVT-Data-Hub` |
| `tickets` | `.scratch\hub\issues` |
| `check` | the command (`python\python.exe -B -m pipeline.cli test` at the repo root), the pattern of a failing item (`^Row (\d+),`), the pattern of its summary line (`samples answer`) |
| `rules` | the line every session's prompt carries: read `.scratch\hub\flow.md` "Unattended runs, round 7" (which names round 4) first |
| `browsers` | this PC's Chrome profiles: `bee0db11-9761-46a1-ab01-bacd73925b4b`, `b93d2a26-02a3-432a-88bc-0265c56421b9` |
| `model` | the default model and effort: `claude-opus-5-5`, `medium`. The page's default selection changes it here |
| `port` | the workspace app's port: `8765`. Lanes a, b, c run theirs on this plus 2, 3, 4 (8767 to 8769); plus 1 is the deck's |
| `shared` | the ignored folders a lane shares through a junction instead of a copy: `hub`, `python`, `seeds` |

The sessions' own permissions are `session-settings.json` in this repo (as `afk-settings.json` had:
the work tools and `mcp__claude-in-chrome` allowed; `AskUserQuestion`, `git push`, `reset --hard`,
`rebase`, `clean`, `commit --amend`, `branch -D`, `checkout -b`, `switch` denied).

### A ticket's session

- `claude -p "<prompt>" --model <model> --effort <effort> --permission-mode dontAsk --settings
  session-settings.json --chrome --output-format stream-json --verbose` (the ticket's own model and
  effort, or the run's default; carrying on and its fix session use the same), in the workspace's repo, on the installed Claude Code
  (`%USERPROFILE%\.local\bin\claude.exe`), stdin from an empty file, and the child's environment
  cleared of `AI_AGENT`, `__PM_AI_MONITORED`, `CLAUDECODE`, `CLAUDE_CODE_*` and `CLAUDE_PID` (SHL's
  app control denies it otherwise, with a popup).
- **The prompt:** `/implement <tickets folder>\<file>`, the settings' `rules` line, and one line
  per tick that is off: "Review is off for this ticket: no /code-review; the Status says `built,
  not reviewed`" and "Clicks are off for this ticket: no browser; write `not clicked (switched
  off)` under Comments".
- **Carrying on** (`--resume <session id>`): "You were stopped partway through `<file>` (<why>).
  Carry on from where you stopped, under the same rules."
- The stream goes to the run record as the session writes it. The program reads from it: the
  session id, the **stage**, the latest tool line, the final reply (the last `result` line), and
  every `rate_limit_event`.
- **Stages,** read from the stream and never going back: Reading, Building (the first Edit or
  Write), Reviewing (`/code-review`), Clicking (the first `mcp__claude-in-chrome` call), Committing
  (the first `git commit`), then Checks once the session has ended.
- Windows is kept awake while a run lasts (`SetThreadExecutionState`), released when it ends.

### Lanes

- **The lane's folder:** at Start the program makes or refreshes a git worktree per lane in the run,
  `<workspace>-lanes\<x>` on branch `lane-<x>` from the main branch, with junctions to the `shared`
  folders and its own `out\`. Its sessions run there, commit on `lane-<x>` and never merge. Their
  prompt carries one more line: "You are in lane <x>: the app runs on port <port>."
- **Checks** run in the lane's folder, against a baseline taken there at Start.
- **Clicks, one lane at a time:** the program cannot pause a session from outside, so the sessions
  take turns. A laned session's prompt says: before your first Chrome call, run the deck's
  `chrome-turn take <x>` (it returns once no other lane holds Chrome, waiting up to 9 minutes a call;
  call it again until it returns "yours"), and `chrome-turn give <x>` when your clicks are done. The
  program frees a lane's turn when its session ends. While a session waits on it, its panel shows
  "Waiting for Chrome".
- **One account:** the lanes share the logged-in account and its limit. Each lane waits and carries
  on by itself; one `/login` frees them all.
- **A lane's failure:** a ticket that fails after its fix stops its own lane; the other lanes go on
  to their end, and the merge waits until Carry on has finished the stopped lane.
- **The merge,** once every lane has ended: each lane into the main branch in lane order, the
  workspace's check after each. A conflict, or a check that fails after a merge, starts one **merge
  session**: a `claude -p` told to use the `resolving-merge-conflicts` skill (it resolves each hunk
  from the tickets and commits behind it, runs the check, commits the merge). If it fails too, the
  run stops on that lane with the conflict named, and the tickets with no Lane line do not start.
- **Lanes need isolation that the workspace allows:** a workspace whose check or app writes into a
  shared folder runs one lane until that is fixed (`decisions\0026`).

### The checks

After a ticket's session ends, all of these, or the ticket **failed**:

1. The session ended cleanly: exit 0, a final reply, not an error.
2. A new commit sits on top of the commit before it (the old HEAD still under HEAD).
3. The ticket's Status line changed.
4. Nothing is left uncommitted (files untracked before the run are ignored).
5. The workspace's check shows no failing item that was not failing when the run started (its
   baseline, taken at Start).

A Status starting `held` passes and is shown HELD; a later ticket blocked by a held one is SKIPPED.
A ticket whose blockers are not `done`, `built` or `held` stops the run before it starts. A laned
ticket's blockers must be in its own lane or already built (checked before Start).

### What can interrupt a ticket

| What | How it is seen | What the program does |
| --- | --- | --- |
| **Usage limit** | a result with status 429, or an error result saying "hit your ... limit", in any `result` line, not only the last (a finished reply quoting the words is not one) | Badge LIMIT, Windows notice. Waits until the reset (`resetsAt` of the session's `rate_limit_event`, plus 3 minutes) or until the login changes, whichever first, then carries on the same session, work kept |
| **Account switched** | `~/.claude.json` `oauthAccount.emailAddress`, or the write time of `~/.claude/.credentials.json`, changed | Carries on within a minute. With Clicks on, runs the Chrome check first (the browser follows the account) |
| **Login refused** | an error result with 401/403 or a login message, and not a Cloudflare page | Waits for a new `/login`, checked each minute, up to 12 hours |
| **No connection** | `ENOTFOUND`, `ECONNRESET`, `ETIMEDOUT`, `EAI_AGAIN`, "Can't reach the API", overloaded, or a Cloudflare page ("Attention Required") | Tries again every 10 minutes, up to 3 hours. A Cloudflare page is the network, never the login |
| **Ran too long** | 8 hours on one ticket | Ends the session's process tree; the run stops |
| **Interrupted too often** | 30 carry-ons on one ticket | The run stops |

The switch of account is always Marvin's (`/login` in any Claude window). The program never switches
logins (`decisions\`).

### Chrome

Before Start (once, not per lane), before each ticket with Clicks on, and when the account changes
mid-ticket with Clicks on, a short check: `claude -p "<load list_connected_browsers with ToolSearch,
call it, reply with its raw result>" --chrome --model haiku --permission-mode dontAsk --allowedTools
ToolSearch,mcp__claude-in-chrome__list_connected_browsers --output-format json`; the answer is in the
JSON's `result`. One of the settings' `browsers` listed: go on. Neither: the run **pauses** (badge
CHROME), a Windows notice, and it waits for **Carry on**. A browser lost mid-ticket: the session
skips its clicks with the reason, and the end-of-run click pass does them. Another machine's
browser is never used.

### Fixing

A ticket that fails its checks gets **one fix session**, started by the program, under the
ticket's ticks: it reads what failed and the ticket's reply, fixes it, code included, runs the
workspace's check (and `/code-review` if Review is on), commits, and the checks run again. Its
record:

- Status `**Status:** built (unattended run, fixed by a fix session, <YYYY-MM-DD>)`, or `built, not
  reviewed (...)` with Review off.
- Comments: "Fixed by a fix session: <the failed check>; changed <files>; commit <hash>".
- Commit subject `Ticket <NN>, fix session: <the failed check>`.

A second failure **stops** the run (Windows notice). Carry on then re-checks that ticket and stays
stopped if it still fails.

### Stop and Carry on

- **Stop** ends every running session's process tree (every lane's) cleanly, keeps its work, and
  records where it was. Nothing after it starts.
- **Carry on** re-checks the stopped ticket first. Checks pass: it counts as built and the run goes
  on. It was stopped mid-work: its session carries on with `--resume`. It failed after its fix: it
  stays stopped.
- **After a crash or a restart** the program rebuilds where it was from the run record. A session
  still running is adopted and watched; otherwise the run shows Stopped ("the program stopped at
  <time>") with Carry on.

### The end of a run

When the last ticket is checked (after the merge and the tickets with no Lane line), the program
starts two sessions, on the main branch:

1. **The click pass** (only if a ticket with Clicks on skipped them): one `--chrome` session clicks
   every skipped check of the run in one pass and writes each result under its ticket's Comments.
2. **The summary**: from the run record, it writes Marvin's summary (`runs\<run>\summary.md`: what
   was built, fixed, not reviewed, decided without him per ticket, before and after, clicks skipped
   then done, defects filed as `needs-triage`, what he should click) and the run's **field notes**
   entry (below), and commits the field notes in this repo.

Then the run is Finished (Windows notice).

### Notifications

- **Windows,** sent by the program, so they work at a limit: LIMIT, CHROME, a second failure, the
  finish. `Windows.UI.Notifications.ToastNotificationManager` from PowerShell 5.1, app id
  `{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe`.
- **Phone,** from the `/afk-deck` window only: CHROME, a second failure, the finish. It works only
  while Remote Control is connected there (each `/login` drops it) and that account has usage left.
  No outside service.

### `/afk-deck`, the optional window

A user skill, typed in a Claude window opened in the workspace. It opens the page if the program is
not up, carries news to the phone, answers questions about the run from the run record, and restarts
the program if it died (2 of 22 earlier runs did). It watches the program's events; each look tells
the program it is there, which the page shows as the phone status. The run never depends on it.

### The records

- **Run record** (`runs\<YYYY-MM-DD_HHMM>\`, out of git): `events.jsonl`, one JSON line per event
  with its time (run started, ticket started, stage, session started or carried on, limit, account,
  Chrome check, checks, fix, stop, note, finished), and per session its stream, its stderr, its
  reply and its check output. The page and the program's state are read from it. Written with
  retries, read with sharing, so a reader never blocks the writer.
- **Decisions** (`decisions\`): one short file per choice, Marvin's words and the reason.
- **Field notes** (`field-notes\`): one entry per run, written by the summary session from the run
  record: every stop, pause, limit wait, Chrome gap, fix that worked or not and false alarm, the time
  each cost, and what a product would need instead, plus Marvin's notes from the page's Note box.
- Decisions and field notes name no SHL data (no project names, customers, Bailey facts, ticket
  titles or account emails), so they can travel with the product.

## The page

One page at `http://127.0.0.1:8766`, its own look (drawn dark; the built page follows Windows' light
or dark). It refreshes itself while a run lasts.

**Always there, the header:** AFK Deck and the workspace's name; **Logged in** (the account); the
**5-hour** and **Weekly** use, each a bar with its percent and reset time (from each session's
`rate_limit_event`, live while one runs, the last seen otherwise); the **Chrome** status (which
account's window is connected, or none); the **Phone** status (`/afk-deck` open, none, or silent at
the limit).

**The run bar:** "N of M built", one segment per ticket in its badge's color, when it started and
how long so far, and the run's one button (Start, Stop, Carry on, or New run).

**The ticket table:** #, Ticket (its title), State (a badge), Build, Review, Clicks, and Time (or
Blocked by, before a run). A waiting ticket's ticks can still change during a run; a started one's
are locked. Each row has an **Advanced** control that opens the ticket's Model and Effort, each
"Default" until set; a ticket with its own shows them as a badge (`Sonnet 5.5 · high`). Locked like
the ticks once the ticket starts. A ticket with a Lane line shows a **Lane** badge (A, B, C), read
from the file. The Chrome check keeps its own `--model haiku`.

**Badges:** READY, LEFT OUT (before a run); WAITING, RUNNING, BUILT, BUILT, NO REVIEW, FIXED, LIMIT,
CHROME, FIXING, FAILED, HELD, SKIPPED, STOPPED.

**The side panel** changes with the state. **Note** sits under it whenever a run exists: a box and
**Save note**, saved to the run record with the time and the ticket, "N notes this run".

### The seven states (one artboard each)

| State | Artboard | The banner and the run's button | The side panel |
| --- | --- | --- | --- |
| **Ready to start** | `Ready` | "N tickets ready"; four ticks: nothing uncommitted, blockers built, Chrome connected, check baseline taken; **Start N tickets** (off when none is ticked) | **This run:** to build, reviewed, clicked counts; the **default model and effort** (two pickers, kept in the settings); order, rules the sessions read, the check, "one fix session, then stop". **Last run.** The table's column heads carry a tick that sets the whole column |
| **Running** | `Main` | run bar with **Stop** | **Now building,** one panel per running lane, stacked, headed A, B, C: number, title, the stages with time in each, so far / sessions / account tiles, the latest tool line, or "Waiting for Chrome". Then **Merging lane a/b/c** in the same shape. **Latest reply** with Open in full |
| **Usage limit** | `Limit` | One banner while any lane waits on a limit: "Usage limit on <account>. Switch with /login in any Claude window and <NN> carries on within a minute, its work kept. Or it waits for the reset"; a countdown to the reset; **Stop** | Now building paused at its stage, "work saved, session kept" |
| **Chrome missing** | `Chrome` | "Paused: no Chrome for <account>. Open its Chrome window with the Claude extension connected, then Carry on"; **Carry on**, **Stop** | **Browsers this PC has**, each with its state; Now building paused |
| **Fixing a ticket** | `Fixing` | "Fixing <NN>: its checks failed", the failed check, "fix 1 of 1"; **Stop** | **Fix session** with its stages (Reading what failed, Fixing, Reviewing the fix, Committing, Checks again); **What failed**, each check passed or not, and the ticket's reply |
| **Stopped** | `Stopped` | "Stopped: <why>", what is left, the time, who was told; **Carry on from <NN>** | **What failed:** each try (ticket session, fix session) with its time, what failed and its reply; what Carry on will do |
| **Finished** | `Finished` | "Finished: N of M built", "each ticket waits for your own click before you mark it done"; **New run** | **Summary for you:** built, fixed, not reviewed, decided without you, then before and after, clicks skipped then done, fixed by a fix session, defects filed, field notes written; Open in full |

### The look

From the canvas. Fonts: Inter (text), Space Grotesk (titles, counts), JetBrains Mono (numbers,
commands). Dark colors:

| Token | Dark | Used for |
| --- | --- | --- |
| page | `#0E1014` | background |
| header | `#13161C` | the header |
| panel | `#161A21`, border `#262B36` | sections |
| tile | `#1C212A` | number tiles, waiting badge |
| text | `#E7E9EE`, soft `#C9D1DD`, muted `#A3ABB9`, faint `#7F889A` | text |
| accent | `#4C9BFF` (buttons, ticks), `#7DB8FF` (running) | Start, Carry on, RUNNING |
| good | `#5EE0A8` on `#12352A` | BUILT, connected |
| soft good | `#A8DCC6` on `#1E2C28` | BUILT, NO REVIEW |
| fixed | `#C9B3FF` on `#2A2440` | FIXED, FIXING |
| wait | `#FFC266` on `#3A2A10` | LIMIT, CHROME |
| bad | `#FF8F7A` on `#3D1A16`; banner `#2A1512`, border `#5E2A22` | FAILED, STOPPED, Stop |
| logo | `#FFB547` | the deck mark |

The light theme keeps the same roles with light grounds and darker text that passes 4.5:1.
Buttons are 44 px tall; ticks 18 px with a 44 px target.

## Lessons from the old scripts

`afk.ps1`, `afk-progress.ps1` and `afk-settings.json` (in the workspace's `.scratch\hub\`) are
lessons, not a base. They leave there once the deck has built its first lane (Marvin's step in that
workspace). What they taught is in the sections above: the limit message is not always the last
`result` line; a Cloudflare page is the network, not the login (it once waited 4.7 hours for a
`/login` never needed); ticket numbers pass 99 (the number is what comes before the first dash);
a reader holding the log without write sharing killed the runner (retry the write, never die of
it); Windows PowerShell 5.1 loses a child's exit code unless its handle is taken.

## Facts for the build

Tested on this PC, 2026-11-19 and 2026-11-20:

- The Chrome check above exited 0 four times.
- A session's `--output-format stream-json` carries `rate_limit_event` lines:
  `rate_limit_info.unifiedWindows.five_hour` and `.seven_day`, each with `utilization` (0 to 1) and
  `resetsAt` (Unix seconds).
- The login: `~/.claude.json` `oauthAccount.emailAddress`; `~/.claude/.credentials.json`'s write
  time changes at each `/login`.
- A Windows notice from PowerShell 5.1 with the app id above was shown and kept in the Action Center.
- Between 13 and 16 November an account was switched 12 times mid-ticket; each carried on the same
  session, work kept, none lost.
- Evidence of past runs, read-only: `DEVT-Data-Hub-WS\.scratch\02-data-lake\logs\`, `run.log` per
  run and `<NN>-session*.jsonl` per attempt: 22 runs, 66 tickets built.
