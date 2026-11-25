> *Written by AI, 2026-11-20, from Marvin's word ("we should have model selection for builds (for
> each individual ticket as an advanced option), otherwise it will follow the default selection").*

# 17: Each ticket's sessions run on the default model and effort, or its own

**Category:** enhancement
**Status:** in progress (main)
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

- [ ] A unit test: the command for a ticket with no own choice carries the default; with its own,
      carries its own; a carry-on carries the same.
- [ ] On the sample workspace, two tickets, one set to Sonnet 5.5 at low under Advanced: each
      session's stream init line names the model it was given.
- [ ] Changing the default on the page writes the settings entry, and a reload shows it.
- [ ] Clicked in Chrome: the default pickers, a row's Advanced pickers, the badge appearing, and the
      pickers locked once that ticket starts.

## Comments
