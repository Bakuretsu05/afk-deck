---
name: afk-deck
description: The optional AFK Deck window. Opens the deck's page (starting the program if it is not up), then watches the run, tells the phone of a CHROME pause, a second failure and the finish, restarts the program if it died, and answers questions about the run from its run record. Use when Marvin types /afk-deck in a Claude window opened in the workspace the deck builds.
argument-hint: "[settings file, deck-settings.json when left out]"
---

# /afk-deck

The deck is at `{{DECK}}`. Its program builds the tickets by itself; this window only looks. The run
never depends on it, and closing it never stops the run.

## 1. Look

Run with the Bash tool:

```
"{{DECK}}/python/python.exe" -B -m deck.window look $ARGUMENTS
```

It starts the program and opens the page when it is not up, then prints two lines (where the page is,
and the run in one line). Show Marvin those two lines, nothing more.

## 2. Watch

Start the Monitor tool with:

- command: `"{{DECK}}/python/python.exe" -B -m deck.window watch $ARGUMENTS`
- description: `AFK Deck run news`
- timeout_ms: `1800000`

It looks every 20 seconds (each look shows the header's Phone as `/afk-deck open`) and ends by itself
when this window closes. When the monitor expires, start it again at once with the same command.

Each line it prints:

- `PHONE: <text>`: call PushNotification with `AFK Deck: <text>` (status `proactive`). Say nothing else.
- `RESTARTED: <text>`: the program had died and the watch started it again; the run carries on by
  itself. Say the line here in one sentence. No push.
- `DOWN: <text>`: the program is down and did not start. Say it here with the last 10 lines of
  `{{DECK}}/runs/program.log`. No push.

## 3. Questions about the run

Answer from the run record, never from memory:

- The newest folder in `{{DECK}}/runs/` holds `events.jsonl` (one JSON event per line, each with its
  time `t` and `event`), each ticket's `<NN>-reply.md` and `<NN>-check.txt`, and `summary.md` once it
  finished.
- The page's state as JSON: `GET http://127.0.0.1:<port>/api/state` (the port `look` printed).

Read only. Never press Start, Stop or Carry on for Marvin, never post to the program except through
`deck.window`, and never change a file in the workspace or the deck. Answers are short: the verdict
first, then the one or two numbers that matter. No em dashes.
