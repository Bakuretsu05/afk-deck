r"""Starts the deck: `python\python.exe -B -m deck [settings.json]`. A second start finds the port taken.

`python\python.exe -B -m deck --port [settings.json]` only prints the port the settings give (8766
unless the entry says `port`, as a build lane's sample settings do).
"""
import json
import os
import socket
import sys

from deck import record

PORT = 8766


def load(argv):
    settings = argv[0] if argv else os.path.join(record.ROOT, "deck-settings.json")
    with open(settings, encoding="utf-8") as f:
        ws = json.load(f)["workspaces"][0]
    return settings, ws, int(ws.get("port", PORT))


def main():
    args = sys.argv[1:]
    if args[:1] == ["--port"]:
        print(load(args[1:])[2])
        return
    settings, ws, port = load(args)

    probe = socket.socket()
    try:
        probe.bind(("127.0.0.1", port))
    except OSError:
        print(f"AFK Deck is already up on {port}")
        return
    finally:
        probe.close()

    # Started hidden (pythonw), its output would go to a console that closes: it goes to runs\ instead.
    if os.path.basename(sys.executable).lower() == "pythonw.exe" or sys.stdout is None:
        os.makedirs(record.RUNS, exist_ok=True)
        log = open(os.path.join(record.RUNS, "program.log"), "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = log

    from deck.app import make_app
    print(f"{record.now()} AFK Deck on http://127.0.0.1:{port}, workspace {ws['name']}, settings {settings}")
    make_app(ws, settings).run(host="127.0.0.1", port=port, threaded=True)


if __name__ == "__main__":
    main()
