#!/usr/bin/env python3
"""Print a status brief from TRACKER.md.

Usage:
    python scripts/status.py --me Sahana
    python scripts/status.py --me Suraj --date 2026-11-26   # pretend it's another day
    python scripts/status.py                                 # uses $POC_ME or git user.name
    python scripts/status.py --me Sahana --update sod        # draft start-of-day plan
    python scripts/status.py --me Sahana --update eod        # draft end-of-day update

Standard library only, so it runs before any project setup.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import re
import subprocess
import sys
from pathlib import Path

PEOPLE = ("Sahana", "Suraj")
OPEN = {"todo", "doing", "blocked", "at-risk"}
CLOSED = {"done", "cut", "passed"}


def parse_tables(md: str) -> list[tuple[str, list[dict[str, str]]]]:
    """Return (section heading, rows) for every markdown table in the file."""
    out: list[tuple[str, list[dict[str, str]]]] = []
    section = ""
    lines = md.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("## "):
            section = line[3:].strip()
        if line.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s:\-|]+\|\s*$", lines[i + 1]):
            header = [c.strip() for c in line.strip().strip("|").split("|")]
            rows = []
            i += 2
            while i < len(lines) and lines[i].startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                cells += [""] * (len(header) - len(cells))
                rows.append(dict(zip(header, cells)))
                i += 1
            out.append((section, rows))
            continue
        i += 1
    return out


def to_date(s: str) -> dt.date | None:
    try:
        return dt.date.fromisoformat(s.strip())
    except ValueError:
        return None


def who_am_i(arg: str | None) -> str | None:
    raw = arg or os.environ.get("POC_ME")
    if not raw:
        try:
            raw = subprocess.run(["git", "config", "user.name"], capture_output=True, text=True).stdout
        except OSError:
            raw = ""
    raw = (raw or "").lower()
    for p in PEOPLE:
        if p.lower() in raw:
            return p
    return None


def fmt_day(d: dt.date, today: dt.date) -> str:
    delta = (d - today).days
    if delta == 0:
        rel = "today"
    elif delta == 1:
        rel = "tomorrow"
    elif delta > 1:
        rel = f"in {delta} days"
    elif delta == -1:
        rel = "1 day overdue"
    else:
        rel = f"{-delta} days overdue"
    return f"{d.strftime('%a %d %b')} ({rel})"


def task_line(t: dict[str, str], today: dt.date, show_owner: bool = False) -> str:
    due = to_date(t.get("Due", ""))
    when = fmt_day(due, today) if due else "no date"
    owner = f" [{t['Owner']}]" if show_owner else ""
    status = t.get("Status", "")
    note = f" · {t['Notes']}" if t.get("Notes") else ""
    return f"  {t['ID']:<6} {status:<8} {when:<26} {t['Task']}{owner}{note}"


CHANGELOG_RE = re.compile(r"^- (\d{4}-\d{2}-\d{2}) · ([^·]+) · ([^·]+) · (.+)$")


def draft_update(kind, me, today, tasks, gates, decisions, md, status) -> None:
    mine = [t for _, t in tasks if t.get("Owner", "").lower() == me.lower()]
    open_mine = sorted([t for t in mine if status(t) in OPEN], key=lambda t: to_date(t.get("Due", "")) or dt.date.max)
    blocked = [t for t in mine if status(t) == "blocked"]
    at_risk = [
        t
        for t in mine
        if status(t) == "at-risk" or ((d := to_date(t.get("Due", ""))) and d < today and status(t) in OPEN)
    ]
    overall = "Blocked" if blocked else "At risk" if at_risk else "On track"
    waiting = [d for d in decisions if status(d) == "proposed"]
    nxt_gate = next(
        (g for g in sorted(gates, key=lambda g: to_date(g.get("Date", "")) or dt.date.max) if status(g) not in CLOSED),
        None,
    )
    day = today.strftime("%a %d %b")

    def line(t):
        return (
            f"- {t['ID']} {t['Task']} (due {fmt_day(to_date(t['Due']), today)})"
            if to_date(t.get("Due", ""))
            else f"- {t['ID']} {t['Task']}"
        )

    print(f"--- Draft: {'start-of-day plan' if kind == 'sod' else 'end-of-day update'} · {me} · {day} ---\n")
    if kind == "sod":
        today_list = [
            t for t in open_mine if status(t) == "doing" or (to_date(t.get("Due", "")) or dt.date.max) <= today
        ]
        if not today_list:
            today_list = open_mine[:2]
        print(f"Plan for today ({day}):")
        for t in today_list:
            print(line(t))
        if nxt_gate:
            print(f"\nNext gate: {nxt_gate['Gate']} on {fmt_day(to_date(nxt_gate['Date']), today)}")
        print(f"\nStatus: {overall}")
        for t in blocked + at_risk:
            print(f"- {t['ID']}: {t.get('Notes') or 'reason not recorded'}")
        if waiting:
            print(f"\nNeed: decisions {', '.join(d['#'] for d in waiting)} still unconfirmed")
        print()
        return

    done_today = []
    for raw in md.splitlines():
        m = CHANGELOG_RE.match(raw.strip())
        if m and m.group(1) == today.isoformat() and me.lower() in m.group(2).lower():
            done_today.append((m.group(3).strip(), m.group(4).strip()))
    print("1. Work completed and evidence:")
    if done_today:
        for tid, what in done_today:
            print(f"- {tid}: {what}")
    else:
        print("- [nothing in today's changelog: add entries with evidence before sending]")
    print(f"\n2. Current status: {overall}")
    for t in blocked + at_risk:
        print(f"- {t['ID']} {t['Task']}: {t.get('Notes') or 'reason not recorded'}")
    print("\n3. Next steps:")
    for t in open_mine[:3]:
        print(line(t))
    print("\n4. Help or decisions needed:")
    needs = [f"- {t['ID']}: {t.get('Notes') or 'blocked, details missing'}" for t in blocked]
    if waiting:
        needs.append(f"- Decisions {', '.join(d['#'] for d in waiting)} still waiting on confirmation")
    print("\n".join(needs) if needs else "- None")
    print("\n5. Changes affecting scope or timeline:")
    changes = []
    for section_rows in [r.split("\n## ", 1)[0] for r in md.split("## Decision log", 1)[1:2]]:
        for raw in section_rows.splitlines():
            if raw.startswith(f"| {today.isoformat()} |"):
                cells = [c.strip() for c in raw.strip().strip("|").split("|")]
                if len(cells) >= 3:
                    changes.append(f"- {cells[2]}")
    print("\n".join(changes) if changes else "- None")
    print()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--me", help="Sahana or Suraj")
    ap.add_argument("--date", help="override today's date, YYYY-MM-DD")
    ap.add_argument("--update", choices=["sod", "eod"], help="draft a start- or end-of-day update")
    ap.add_argument("--file", default=str(Path(__file__).resolve().parent.parent / "TRACKER.md"))
    a = ap.parse_args()

    today = to_date(a.date) if a.date else dt.date.today()
    if today is None:
        print("Bad --date, use YYYY-MM-DD", file=sys.stderr)
        return 2
    me = who_am_i(a.me)

    path = Path(a.file)
    if not path.exists():
        print(f"Can't find {path}", file=sys.stderr)
        return 2
    tables = parse_tables(path.read_text(encoding="utf-8"))

    tasks: list[tuple[str, dict[str, str]]] = []
    gates: list[dict[str, str]] = []
    decisions: list[dict[str, str]] = []
    for section, rows in tables:
        for r in rows:
            if "Gate" in r and "Condition" in r:
                gates.append(r)
            elif "Decision" in r and "Our proposal" in r:
                decisions.append(r)
            elif "ID" in r and "Owner" in r and "Due" in r:
                tasks.append((section, r))

    def status(t: dict[str, str]) -> str:
        return t.get("Status", "").strip().lower()

    if a.update:
        if not me:
            print("Say who you are: --me Sahana or --me Suraj", file=sys.stderr)
            return 2
        md = path.read_text(encoding="utf-8")
        draft_update(a.update, me, today, tasks, gates, decisions, md, status)
        return 0

    # current phase = first phase with an open task
    phase = next((s for s, t in tasks if status(t) in OPEN), "All phases complete")

    bar = "=" * 72
    print(bar)
    print(f"PII redaction POC · status for {me or 'the team'} · {today.strftime('%a %d %b %Y')}")
    print(f"Current phase: {phase}")
    print(bar)

    # gates
    upcoming = [g for g in gates if status(g) not in CLOSED and to_date(g.get("Date", ""))]
    upcoming.sort(key=lambda g: to_date(g["Date"]))
    if upcoming:
        g = upcoming[0]
        print(f"Next gate: {g['Gate']} on {fmt_day(to_date(g['Date']), today)} · {g['Status']}")
        print(f"  {g['Condition']}")
        if g.get("Notes"):
            print(f"  Note: {g['Notes']}")
        if len(upcoming) > 1:
            g2 = upcoming[1]
            print(f"Then: {g2['Gate']} on {fmt_day(to_date(g2['Date']), today)}")
    print()

    def section_print(title: str, items: list[dict[str, str]], show_owner: bool = False) -> None:
        if not items:
            return
        print(title)
        for t in items:
            print(task_line(t, today, show_owner))
        print()

    open_tasks = [t for _, t in tasks if status(t) in OPEN]
    by_due = lambda t: to_date(t.get("Due", "")) or dt.date.max  # noqa: E731

    if me:
        mine = sorted([t for t in open_tasks if t.get("Owner", "").lower() == me.lower()], key=by_due)
        overdue = [t for t in mine if (d := to_date(t["Due"])) and d < today]
        due_today = [t for t in mine if to_date(t["Due"]) == today]
        doing = [t for t in mine if status(t) == "doing" and t not in overdue + due_today]
        rest = [t for t in mine if t not in overdue + due_today + doing]
        print(f"YOUR TASKS ({me}): {len(mine)} open")
        print()
        section_print("! Overdue", overdue)
        section_print("Due today", due_today)
        section_print("In progress", doing)
        section_print("Next up", rest[:4])
        if not mine:
            print("  Nothing open. Check the team section or pick up the next phase.\n")

    # team-wide problems
    flagged = sorted([t for t in open_tasks if status(t) in {"blocked", "at-risk"}], key=by_due)
    others_overdue = sorted(
        [
            t
            for t in open_tasks
            if (d := to_date(t["Due"]))
            and d < today
            and (not me or t.get("Owner", "").lower() != me.lower())
            and t not in flagged
        ],
        key=by_due,
    )
    print("TEAM")
    if not flagged and not others_overdue:
        print("  Nothing blocked, at risk or overdue.\n")
    else:
        print()
        section_print("Blocked or at risk", flagged, show_owner=True)
        section_print("Overdue (others)", others_overdue, show_owner=True)

    waiting = [d for d in decisions if status(d) == "proposed"]
    if waiting:
        ids = ", ".join(d["#"] for d in waiting)
        print(f"Decisions still waiting on the leads: {len(waiting)} ({ids})")
        print()

    # progress
    print("PROGRESS")
    phases: dict[str, list[dict[str, str]]] = {}
    for s, t in tasks:
        phases.setdefault(s, []).append(t)
    for s, ts in phases.items():
        done = sum(status(t) in {"done", "cut"} for t in ts)
        width = 20
        filled = round(width * done / len(ts)) if ts else 0
        print(f"  {s[:34]:<34} [{'#' * filled}{'.' * (width - filled)}] {done}/{len(ts)}")
    print(bar)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:  # e.g. piped into head
        sys.exit(0)
