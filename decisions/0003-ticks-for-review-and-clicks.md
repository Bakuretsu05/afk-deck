# 0003: Ticks to switch off review and clicks per ticket

**Decided:** 2026-11-19.

Marvin: "i want the ability to disable the some test or code review to save compute and time".

**What:** each ticket has Build, Review and Clicks ticks, all on by default. Review off: no code
review, and the ticket's Status says `built, not reviewed`. Clicks off: no browser, and the ticket
says `not clicked (switched off)`. The workspace's own check is never off: it takes seconds and is
the run's only guard on the data.

**Why, measured** on 46 ticket sessions: the code review took a median 3.7 of 11.4 minutes (about
30% of the time, 15% of the compute); clicks took 0.5 to 2 minutes per ticket, and a whole lane's
click pass 8 to 25 minutes.
