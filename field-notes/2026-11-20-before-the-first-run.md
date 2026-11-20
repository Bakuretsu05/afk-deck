# 2026-11-20: Findings before the first run

Found while designing the deck (19 and 20 November), before it ran anything.

1. **Chrome is tied to one Claude account.** The Claude extension in Chrome is connected to one
   account. This PC has one Chrome profile per account, both windows left open. Over three account
   switches (2026-11-19), a fresh `claude -p` under each account listed only that account's browser
   and opened a tab in it; a Claude window that was already open kept the browser it first connected
   to across `/login`. So a switch of account mid-run can leave the run with no browser, and a
   browser listed under another machine is never this PC's.
   **A product would need:** a browser check tied to the account, run again after every account
   change, and a pause rather than a silent skip when none is there.
2. **`/login` drops Remote Control.** Each `/login` in a Claude window disconnects that window's
   Remote Control, so phone notices stop until it is reconnected by hand. At a usage limit the
   window cannot answer either.
   **A product would need:** a phone channel that does not depend on a Claude window's login, or a
   page status that shows plainly when the phone is silent (the deck shows "Phone: silent").
3. **A Windows notice from PowerShell 5.1 shows.** A toast sent through
   `Windows.UI.Notifications.ToastNotificationManager` with PowerShell's own app id was shown and
   kept in the Action Center; notifications are enabled for that app id. It needs no Claude account,
   so it works at a limit.
   **A product would need:** its own registered app id, so notices carry its name and can be
   switched off on their own.
