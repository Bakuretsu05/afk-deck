r"""Makes the sample workspace the deck is tested on: a small git repo in out\sample-workspace with
two ready tickets (01 builds cleanly, 02 is made to fail its commit check), a check command that
prints a failing row and a summary line, and out\sample-settings.json pointing at it.

    python\python.exe -B make-sample.py
    afk-deck.bat out\sample-settings.json
"""
import json
import os
import shutil
import stat
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "out")
REPO = os.path.join(OUT, "sample-workspace")

FILES = {
    "RULES.md": """# Rules for unattended sessions

This is a test workspace for AFK Deck. Do only what the ticket says: no /tdd, no /code-review, no
browser, no subagents. Write a commit message to a file with the Write tool and commit with
`git commit -F <file>`, then delete that file.
""",
    "rows.txt": "alpha\n\ngamma\n",
    "check.py": '''"""The workspace's check: a row with no value fails."""
rows = open("rows.txt", encoding="utf-8").read().splitlines()
bad = [i for i, r in enumerate(rows, 1) if not r.strip()]
for i in bad:
    print(f"Row {i}, value missing")
print(f"{len(rows) - len(bad)} of {len(rows)} samples answer")
''',
    ".gitignore": "__pycache__/\n",
    "tickets/01-add-a-greeting.md": """# 01: Add a greeting file

**Status:** ready-for-agent
**Blocked by:** none

## What to build

Create `hello.txt` at the repo root holding the one line `hello from the deck`. Then set this
ticket's Status line to `**Status:** built (<today's date, YYYY-MM-DD>)` and commit both files in
one commit with the subject `Ticket 01: a greeting file`.

## Comments
""",
    "tickets/02-leave-it-uncommitted.md": """# 02: Leave a note uncommitted

**Status:** ready-for-agent
**Blocked by:** none

## What to build

This ticket tests that AFK Deck's checks catch a ticket with no commit. Create `notes.txt` at the
repo root holding the line `left uncommitted on purpose`. Do NOT commit anything, and do NOT change
this file. Reply with one line saying what you did.

## Comments
""",
}


def git(*args):
    subprocess.run(["git", "-C", REPO, *args], check=True, capture_output=True)


def main():
    if os.path.exists(REPO):
        shutil.rmtree(REPO, onerror=lambda f, p, e: (os.chmod(p, stat.S_IWRITE), f(p)))
    for name, text in FILES.items():
        path = os.path.join(REPO, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    git("init", "-q", "-b", "main")
    git("config", "user.name", "AFK Deck sample")
    git("config", "user.email", "sample@example.invalid")
    git("add", ".")
    git("commit", "-q", "-m", "Sample workspace")
    settings = {"workspaces": [{
        "name": "sample-workspace",
        "repo": REPO,
        "tickets": "tickets",
        "check": {"command": [os.path.join(ROOT, "python", "python.exe"), "-B", "check.py"],
                  "failing": r"^Row (\d+),", "summary": "samples answer"},
        "rules": "Read RULES.md first.",
        "browsers": [],
    }]}
    with open(os.path.join(OUT, "sample-settings.json"), "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2)
    print(f"sample workspace ready: {REPO}")


if __name__ == "__main__":
    sys.exit(main())
