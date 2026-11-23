"""Windows notices: a toast from Windows PowerShell 5.1, sent on its own thread so the run never waits
on it; whether it was shown or failed goes to the run record as a `notice` event, never fatal."""
import base64
import os
import subprocess
import threading
from xml.sax.saxutils import escape

from deck import checks, record

POWERSHELL = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                          "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
APP_ID = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"
TITLE = "AFK Deck"
WAIT = 60  # seconds the notice's own thread waits for PowerShell before calling it failed

# The toast's XML comes in through the environment, so no text is ever quoted into the script.
# A failure's message comes back on stdout (stderr from -EncodedCommand is CLIXML).
SCRIPT = """$ErrorActionPreference = 'Stop'
try {
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml($env:AFK_DECK_TOAST)
$toast = New-Object Windows.UI.Notifications.ToastNotification $xml
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($env:AFK_DECK_APP_ID).Show($toast)
} catch { [Console]::Out.WriteLine($_.Exception.Message); exit 1 }
"""


def toast_xml(title, text):
    return (f'<toast><visual><binding template="ToastGeneric"><text>{escape(title)}</text>'
            f'<text>{escape(text)}</text></binding></visual></toast>')


def finish_text(run):
    """ "Finished: N of M built" for a folded run, counted as the page's run bar counts."""
    counted = [t for t in run["tickets"].values() if t.get("state") != "LEFT OUT"]
    built = sum(t.get("state") in ("BUILT", "BUILT, NO REVIEW") for t in counted)
    return f"Finished: {built} of {len(counted)} built"


def send(run, what, text):
    """Shows `text` as a Windows notice; returns at once with the thread that sends it."""
    th = threading.Thread(target=_send, args=(run, what, text), daemon=True)
    th.start()
    return th


def _send(run, what, text):
    error = None
    try:
        env = {**os.environ, "AFK_DECK_TOAST": toast_xml(TITLE, text), "AFK_DECK_APP_ID": APP_ID}
        encoded = base64.b64encode(SCRIPT.encode("utf-16-le")).decode("ascii")
        p = subprocess.Popen([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                              "-EncodedCommand", encoded], env=env, stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=checks.NO_WINDOW)
        try:
            out, err = p.communicate(timeout=WAIT)
        except subprocess.TimeoutExpired:
            p.kill()
            p.communicate()
            raise RuntimeError(f"PowerShell took over {WAIT} s")
        if p.returncode != 0:
            msg = (out or err or b"").decode("utf-8", errors="replace").strip().splitlines()
            error = f"exit {p.returncode}" + (f": {msg[0]}" if msg else "")
    except Exception as e:  # a notice that fails is recorded, never fatal
        error = f"{type(e).__name__}: {e}"
    record.event(run, "notice", what=what, text=text, ok=error is None, **({"error": error} if error else {}))
