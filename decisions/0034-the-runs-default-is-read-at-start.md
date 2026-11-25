# 0034: The run's default model and effort is read at Start

**Decided:** 2026-11-26, building ticket 17 on `decisions\0022`; asked afterwards whether a mid-run
change of the default should reach the tickets still waiting (recommended no), Marvin: "i agree with
you". The rest below was decided without him.

**What:** the settings entry keeps the default as `"model": {"model": "claude-opus-5-5", "effort":
"medium"}`; missing, or a value not in the list, falls back to those. A run reads it once, at Start,
and writes it in its "run started" event, so every ticket of that run (and a Carry on of it) uses the
same default; a change on the page during a run counts from the next run. The end of a run's click
pass and summary sessions run on that default too. A ticket's own picks are made on the page before
Start (kept in the page until then, like its ticks) and, during a run, while it waits; each is written
to the run record, and "ticket started" names the model and effort it runs on.

**Why:** one run should not change model under a ticket waiting its turn without that ticket's own
pick saying so; the record then shows exactly what each session was given.
