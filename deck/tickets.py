"""Reads a workspace's ticket files: `NN-slug.md`, a `# NN: title` line, `**Status:**`, `**Blocked by:**`."""
import os
import re
from dataclasses import dataclass, field

READY = "ready-for-agent"
_NAME = re.compile(r"^(\d{2,3})-.+\.md$")
_TITLE = re.compile(r"^#\s+\d+:\s*(.+?)\s*$")
_STATUS = re.compile(r"^\*\*Status:\*\*\s*(.+?)\s*$")
_BLOCKED = re.compile(r"^\*\*Blocked by:\*\*\s*(.+?)\s*$")


@dataclass
class Ticket:
    number: str
    file: str
    title: str = ""
    status: str = ""
    blocked_by: list = field(default_factory=list)

    @property
    def ready(self):
        return self.status == READY


def read_ticket(path):
    name = os.path.basename(path)
    m = _NAME.match(name)
    number = m.group(1) if m else name.split("-", 1)[0]
    t = Ticket(number=number, file=name)
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.rstrip("\n")
            if line.startswith("## "):
                break  # Comments and later sections never hold the ticket's own fields
            if not t.title and (mt := _TITLE.match(line)):
                t.title = mt.group(1)
            elif not t.status and (ms := _STATUS.match(line)):
                t.status = ms.group(1)
            elif not t.blocked_by and (mb := _BLOCKED.match(line)):
                t.blocked_by = re.findall(r"\b\d{2,3}\b", mb.group(1))
    return t


def list_tickets(folder):
    found = [read_ticket(os.path.join(folder, n)) for n in os.listdir(folder) if _NAME.match(n)]
    return sorted(found, key=lambda t: int(t.number))


PASSES = ("done", "built", "held")


def built_badge(status):
    """The badge of a ticket that passed its checks, from its Status line now."""
    if status.startswith("held"):
        return "HELD"
    return "BUILT, NO REVIEW" if status.startswith("built, not reviewed") else "BUILT"


def run_order(numbers):
    """Ticket numbers in number order (99 before 100), each once."""
    return sorted(set(numbers), key=int)


def gate(blocked_by, status_of, skipped=()):
    """Whether a ticket may start: ("go", None), ("skip", blocker) or ("stop", blocker).

    `status_of` maps a ticket number to its Status line now (missing: no such ticket); `skipped` are
    this run's skipped tickets. A held or skipped blocker skips the ticket; a blocker not done, built or
    held stops the run.
    """
    for b in blocked_by:  # a held or skipped blocker skips it, whatever the others are
        if b in skipped or status_of.get(b, "").startswith("held"):
            return "skip", b
    for b in blocked_by:
        if not status_of.get(b, "").startswith(PASSES):
            return "stop", b
    return "go", None
