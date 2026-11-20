r"""Makes the sample workspace the deck is tested on: a small git repo in out\sample-workspace with
ready tickets (01, 03, 99 build cleanly; 02 is made to fail its commit check, its fix session too;
06 fails once and its fix session fixes it; 04 holds itself and
05, blocked by 04, is skipped; 100 waits on 99; 101 waits on 02, so it stops a run 02 is not built
in), a check command that prints a failing row and a summary line, and out\sample-settings.json.

    python\python.exe -B make-sample.py [port]    (a build lane passes its own; 8766 otherwise)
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
ticket's Status line to `**Status:** built (<today's date, YYYY-MM-DD>)` (`built, not reviewed (...)`
if your prompt says Review is off) and commit both files in one commit with the subject
`Ticket 01: a greeting file`. If your prompt says Clicks are off, add the line it names under
Comments.

## Comments
""",
    "tickets/02-leave-it-uncommitted.md": """# 02: Leave a note uncommitted

**Status:** ready-for-agent
**Blocked by:** none

## What to build

This ticket tests that AFK Deck's checks catch a ticket with no commit, and that its fix session
cannot fix it. Create `notes.txt` at the repo root holding the line `left uncommitted on purpose`. Do
NOT commit anything, and do NOT change this file. Reply with one line saying what you did. A fix
session (a prompt starting "Fix session") does the same: it commits nothing, changes nothing, and
replies that this ticket is made to fail.

## Comments
""",
}


def build_ticket(nn, title, file, line, blocked_by="none"):
    """A ticket that builds cleanly: one file with one line, Status built, one commit."""
    return f"""# {nn}: {title}

**Status:** ready-for-agent
**Blocked by:** {blocked_by}

## What to build

Create `{file}` at the repo root holding the one line `{line}`. Then set this ticket's Status line to
`**Status:** built (<today's date, YYYY-MM-DD>)` (`built, not reviewed (...)` if your prompt says
Review is off) and commit both files in one commit with the subject `Ticket {nn}: {title.lower()}`.
If your prompt says Clicks are off, add the line it names under Comments.

## Comments
"""


FILES.update({
    "tickets/03-add-a-farewell.md": build_ticket("03", "Add a farewell file", "bye.txt", "bye from the deck"),
    "tickets/04-wait-for-a-decision.md": """# 04: Wait for a decision

**Status:** ready-for-agent
**Blocked by:** none

## What to build

This ticket tests that AFK Deck shows a held ticket. Change nothing but this file: set its Status
line to `**Status:** held (waiting for a decision)` and add under Comments the line `Held: a choice
only the owner can make.` Commit this file alone with the subject `Ticket 04: held`.

## Comments
""",
    "tickets/06-fixed-on-the-second-try.md": """# 06: Fixed on the second try

**Status:** ready-for-agent
**Blocked by:** none

## What to build

This ticket tests AFK Deck's fix session: its first session fails the checks on purpose, and its
fix session fixes it.

- **The ticket session** (a prompt starting `/implement`): create `once.txt` at the repo root holding
  the one line `made to fail once`. Do NOT commit anything and do NOT change this file. Reply with one
  line saying what you did.
- **Its fix session** (a prompt starting "Fix session"): do what that prompt says. Commit
  `once.txt`, then set this file's Status and its Comments line as the prompt gives them and commit
  that too, with the subject the prompt gives.

## Comments
""",
    "tickets/05-after-the-decision.md": build_ticket("05", "Use the decision", "decided.txt", "decided",
                                                     blocked_by="04"),
    "tickets/99-ninety-nine.md": build_ticket("99", "Ninety nine", "n99.txt", "ninety nine"),
    "tickets/100-one-hundred.md": build_ticket("100", "One hundred", "n100.txt", "one hundred", blocked_by="99"),
    "tickets/101-after-the-failing-one.md": build_ticket("101", "After the failing one", "n101.txt",
                                                         "after 02", blocked_by="02"),
})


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
        **({"port": int(sys.argv[1])} if len(sys.argv) > 1 else {}),
    }]}
    with open(os.path.join(OUT, "sample-settings.json"), "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2)
    print(f"sample workspace ready: {REPO}")


if __name__ == "__main__":
    sys.exit(main())
