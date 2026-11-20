# 0013: Notifications: Windows from the program, phone from the window

**Decided:** 2026-11-20. Marvin: "rec".

**What:** Windows notices sent by the program for LIMIT, CHROME, a second failure and the finish.
Phone notices from the `/afk-deck` window only, for CHROME, a second failure and the finish. No
outside service.

**Why:** a Claude session cannot answer on an account at its limit, so the limit warning must come
from the program itself; a Windows notice from PowerShell 5.1 was tested and shows (field notes,
2026-11-20). The phone is reached through Remote Control, which only a Claude window has, and which
each `/login` drops. An outside push service would send run details off the PC.
