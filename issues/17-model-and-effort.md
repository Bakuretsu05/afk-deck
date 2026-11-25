> *Written by AI, 2026-11-20, from Marvin's word ("we should have model selection for builds (for
> each individual ticket as an advanced option), otherwise it will follow the default selection").*

# 17: Each ticket's sessions run on the default model and effort, or its own

**Category:** enhancement
**Status:** built (2026-11-26)
**Blocked by:** 03, 12
**Design:** `design.md`: The words (Model), Settings (`model`), A ticket's session (the command),
The page (the ticket table's Advanced control, the Ready state's This run panel);
`decisions\0022`.
**Target:** the canvas's `Ready` artboard (This run panel, the ticket table).

## What to build

- The settings entry's `model` holds the default: `claude-opus-5-5` and `medium`. Missing: those.
- The This run panel shows two pickers, Model and Effort, with the default. Changing one writes it
  to the settings entry, so the next run starts from it.
- Each ticket row has an **Advanced** control that opens two pickers for that ticket, each
  "Default" until set. A ticket with its own shows them as a badge (`Sonnet 5.5 · high`). They change
  while the ticket waits and lock once it starts, like its ticks.
- Models: Opus 5.5 (`claude-opus-5-5`), Sonnet 5.5 (`claude-sonnet-5-5`), Haiku 5.5
  (`claude-haiku-5-5`), Fable 5.2 (`claude-fable-5-2`). Efforts: low, medium, high, xhigh, max.
- Every session of the ticket starts with `--model` and `--effort`: its first, each carry-on and
  its fix session. The run record's "ticket started" event names them, and Now building shows them.
- The Chrome check keeps `--model haiku`.

## Acceptance criteria

- [x] A unit test: the command for a ticket with no own choice carries the default; with its own,
      carries its own; a carry-on carries the same.
- [x] On the sample workspace, two tickets, one set to Sonnet 5.5 at low under Advanced: each
      session's stream init line names the model it was given.
- [x] Changing the default on the page writes the settings entry, and a reload shows it.
- [x] Clicked in Chrome: the default pickers, a row's Advanced pickers, the badge appearing, and the
      pickers locked once that ticket starts.

## Comments

- **Built (2026-11-26, on main):** every session of a ticket (its first, each carry-on, its fix
  session) starts with `--model` and `--effort`: its own pick of each, else the run's default (the
  settings entry's `model`, Opus 5.5 at medium when missing). "ticket started" names both; Now building
  shows them as a badge. This run has Default model and Default effort pickers that write the settings
  entry (`POST /api/model`). Each row has **Advanced** (a Model column): two pickers, each "Default"
  until set, a badge (`Sonnet 5.5 · low`) once one is; before a run they live on the page and go with
  Start, during a run a waiting ticket's go to the run (`POST /api/own`, an "own pick" event), and a
  started ticket's are locked ("locked: started"), also after the run. The Chrome check keeps
  `--model haiku` and no `--effort`; with a stand-in it now gets the check's own arguments, which
  `tests\stub_chrome.py` logs to `out\stub-chrome-calls.jsonl`. The stub's init line names the model
  and effort it was given, and `out\stub-slow.txt` (seconds) slows its builds so a click can catch a
  ticket running. `deck-settings.json` names the default. Tests: `tests\test_model.py`, 14; 241 pass.
- **Checked on `out\sample-chrome-settings.json` with the stub:** Default effort changed to high on
  the page, the settings file read `high`, a reload showed it. Run of 01 and 03, 03 set to Sonnet 5.5
  at low under Advanced: the init lines read `claude-opus-5-5`/`high` and `claude-sonnet-5-5`/`low`.
  Run of 99 and 100 (builds slowed to 30 s): 99's pickers locked while it ran; 100 set to Haiku 5.5
  while waiting, its badge `Haiku 5.5 · Default`, then locked once it started, Now building
  `Haiku 5.5 · high`, its init line `claude-haiku-5-5`/`high`. Every Chrome check ran with
  `--model haiku`. Clicked in this PC's Chrome (`b93d2a26`).
- **Decided without Marvin** (`decisions\0034`): the settings shape `{"model", "effort"}`; the run's
  default is read at Start, so a page change mid-run counts from the next run; the click pass and
  summary sessions use the run's default; picks made before Start live on the page (lost on reload,
  as ticks are); a picker being chosen from is not rebuilt by the 2-second refresh.
- **Seen, not fixed:** in a narrow window (about 770 px) a badge on one line widens the Model column
  and the run bar's Stop slides partly off screen; at full width it fits.
- **Click:** `afk-deck.bat out\sample-chrome-settings.json`. In This run change Default effort, reload:
  it stays. Open a ready row's **Advanced**, pick a model: the badge appears. Start it with another
  ticket and write `5` into `out\stub-slow.txt` to see a waiting row's pickers live and a running
  one's locked; delete the file after.
