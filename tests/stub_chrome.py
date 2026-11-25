r"""A stand-in for the Chrome check on the sample workspace (out\sample-chrome-settings.json): replies as
`claude -p ... --output-format json` does, its result the browsers listed in out\stub-browsers.json (a
JSON list of {"deviceId", "name"}; none when the file is missing). Rewriting that file is closing or
reopening a Chrome window. Its arguments go to out\stub-chrome-calls.jsonl.
"""
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    with open(os.path.join(ROOT, "out", "stub-chrome-calls.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.time(), "argv": sys.argv[1:]}) + "\n")
    try:
        with open(os.path.join(ROOT, "out", "stub-browsers.json"), encoding="utf-8") as f:
            listed = json.load(f)
    except (OSError, ValueError):
        listed = []
    print(json.dumps({"type": "result", "subtype": "success", "is_error": False,
                      "result": "```\n" + json.dumps(listed) + "\n```"}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
