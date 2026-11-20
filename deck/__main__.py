r"""Starts the deck: `python\python.exe -B -m deck [settings.json]`. A second start finds the port taken."""
import json
import os
import socket
import sys

from deck import record

PORT = 8766


def main():
    settings = sys.argv[1] if len(sys.argv) > 1 else os.path.join(record.ROOT, "deck-settings.json")
    with open(settings, encoding="utf-8") as f:
        ws = json.load(f)["workspaces"][0]

    probe = socket.socket()
    try:
        probe.bind(("127.0.0.1", PORT))
    except OSError:
        print(f"AFK Deck is already up on {PORT}")
        return
    finally:
        probe.close()

    # Started hidden (pythonw), its output would go to a console that closes: it goes to runs\ instead.
    if os.path.basename(sys.executable).lower() == "pythonw.exe" or sys.stdout is None:
        os.makedirs(record.RUNS, exist_ok=True)
        log = open(os.path.join(record.RUNS, "program.log"), "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = log

    from deck.app import make_app
    print(f"{record.now()} AFK Deck on http://127.0.0.1:{PORT}, workspace {ws['name']}, settings {settings}")
    make_app(ws).run(host="127.0.0.1", port=PORT, threaded=True)


if __name__ == "__main__":
    main()
