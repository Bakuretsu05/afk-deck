# 0018: A workspace check with no summary line fails

**Decided:** 2026-11-20, without Marvin, while building ticket 01 (found by its review).

**What:** check 5 ("no failing item that was not failing at the baseline") also fails when the
check's output has no summary line. The check's exit code is ignored, since it may be non-zero
whenever a row fails.

**Why:** a check that crashes prints a traceback and no failing rows, so counting rows alone would
pass a ticket that broke the check itself.
