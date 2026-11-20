# 0022: A default model and effort, and a ticket's own as an advanced option

**Decided:** 2026-11-20. Marvin: "make sure to use Opus 5.5 <medium> on everything", then "we
should have model selection for builds (for each individual ticket as an advanced option),
otherwise it will follow the default selection".

**What:** every session of a ticket (its first, each carry-on, its fix session) starts with
`--model` and `--effort`. The default is Opus 5.5 at medium, chosen on the page and kept in the
settings entry; a ticket may have its own, set under an Advanced control on its row and shown as a
badge.

**Decided without Marvin:** the default is kept in the settings entry, so it outlasts a restart;
the short Chrome check keeps `--model haiku` (it only lists browsers); the advanced pickers lock
once the ticket starts, like its ticks.

**Why:** the model and effort decide both the cost of a ticket and how well it is built, and the
right choice differs per ticket; without a flag a session runs on whatever the account defaults to.
