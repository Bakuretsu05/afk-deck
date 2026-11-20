"""The five checks run after a ticket's session ends, and the reader of the workspace's check output."""
import os
import re
import subprocess
from dataclasses import dataclass, field

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

CLEAN = "Session ended cleanly"
COMMIT = "New commit"
STATUS = "Status changed"
UNCOMMITTED = "Nothing uncommitted"
CHECK = "Workspace check"


@dataclass
class CheckOutput:
    failing: list = field(default_factory=list)
    summary: str = None


def read_check_output(text, failing_pattern, summary_pattern):
    pat, summ = re.compile(failing_pattern), re.compile(summary_pattern)
    failing, summary = set(), None
    for line in text.splitlines():
        if m := pat.search(line):
            failing.add(m.group(1) if m.groups() else line.strip())
        if summ.search(line):
            summary = line.strip()
    return CheckOutput(sorted(failing, key=_order), summary)


def _order(item):
    return (0, int(item), "") if item.isdigit() else (1, 0, item)


def new_failures(baseline, after):
    return sorted(set(after) - set(baseline), key=_order)


def git(repo, *args):
    """Runs git in `repo`; returns its exit code and raw output (unstripped: porcelain lines start with a space)."""
    p = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    return p.returncode, p.stdout or ""


def head(repo):
    return git(repo, "rev-parse", "HEAD")[1].strip()


def porcelain_lines(text):
    return {line for line in text.splitlines() if line.strip()}


def dirty(repo):
    """The lines of `git status --porcelain`, as a set."""
    return porcelain_lines(git(repo, "status", "--porcelain", "--untracked-files=all")[1])


def left_uncommitted(before, after):
    """What a session left uncommitted: every change after it, except files untracked before the run."""
    untracked_before = {line for line in before if line.startswith("?? ")}
    return sorted(after - untracked_before)


def run_check(ws):
    """Runs the workspace's check command at its repo root; returns its combined output."""
    cmd = list(ws["check"]["command"])
    first = os.path.join(ws["repo"], cmd[0])
    if not os.path.isabs(cmd[0]) and os.path.exists(first):
        cmd[0] = first  # Windows resolves a relative program against our folder, not the repo's
    p = subprocess.run(cmd, cwd=ws["repo"], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    return (p.stdout or "") + (p.stderr or "")


def read(ws, text):
    return read_check_output(text, ws["check"]["failing"], ws["check"]["summary"])
