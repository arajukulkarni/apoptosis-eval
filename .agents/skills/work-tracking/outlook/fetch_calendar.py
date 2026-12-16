#!/usr/bin/env python3
"""Read-only: fetch and parse the published Outlook ICS calendar feed.

No OAuth/Graph API needed - just a secret URL from Outlook's
"Publish a calendar" feature, read from OUTLOOK_ICS_URL in .env.

Usage:
  python3 fetch_calendar.py [--start-date YYYY-MM-DD] [--end-date YYYY-MM-DD]
"""

from __future__ import annotations

import argparse
import os
import re
import urllib.request
from datetime import datetime
from pathlib import Path

ENV_PATH = Path(__file__).parent / ".env"


def _load_env() -> dict:
    env = dict(os.environ)
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            env.setdefault(key.strip(), value.strip())
    return env


def _ics_url() -> str:
    url = _load_env().get("OUTLOOK_ICS_URL", "")
    if not url:
        raise RuntimeError(f"Missing OUTLOOK_ICS_URL. Fill it in at {ENV_PATH}")
    return url


def _unfold(raw: str) -> list[str]:
    """ICS lines can be folded: a continuation line starts with a space/tab."""
    lines: list[str] = []
    for line in raw.splitlines():
        if line.startswith((" ", "\t")) and lines:
            lines[-1] += line[1:]
        else:
            lines.append(line)
    return lines


def _parse_dt(value: str) -> str:
    value = value.strip()
    for fmt in ("%Y%m%dT%H%M%SZ", "%Y%m%dT%H%M%S", "%Y%m%d"):
        try:
            return datetime.strptime(value, fmt).isoformat()
        except ValueError:
            continue
    return value


def parse_events(ics_text: str) -> list[dict]:
    events = []
    current: dict | None = None
    for line in _unfold(ics_text):
        if line == "BEGIN:VEVENT":
            current = {}
            continue
        if line == "END:VEVENT":
            if current is not None:
                events.append(current)
            current = None
            continue
        if current is None:
            continue

        # property lines look like NAME;PARAM=X:VALUE or NAME:VALUE
        if ":" not in line:
            continue
        name_part, value = line.split(":", 1)
        name = name_part.split(";")[0]

        if name == "SUMMARY":
            current["summary"] = value
        elif name == "DTSTART":
            current["start"] = _parse_dt(value)
        elif name == "DTEND":
            current["end"] = _parse_dt(value)
        elif name == "LOCATION":
            current["location"] = value
        elif name == "ORGANIZER":
            m = re.search(r"mailto:(.+)", value, re.IGNORECASE)
            current["organizer"] = m.group(1) if m else value
        elif name == "UID":
            current["uid"] = value

    return events


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start-date", help="YYYY-MM-DD, inclusive")
    parser.add_argument("--end-date", help="YYYY-MM-DD, inclusive")
    args = parser.parse_args()

    with urllib.request.urlopen(_ics_url()) as resp:
        ics_text = resp.read().decode("utf-8", "replace")

    events = parse_events(ics_text)

    if args.start_date:
        events = [e for e in events if e.get("start", "") >= args.start_date]
    if args.end_date:
        events = [e for e in events if e.get("start", "") <= args.end_date + "T23:59:59"]

    events.sort(key=lambda e: e.get("start", ""))

    for e in events:
        print(f"{e.get('start', '?')} - {e.get('end', '?')}  {e.get('summary', '(no title)')}")
        if e.get("location"):
            print(f"    location: {e['location']}")
        if e.get("organizer"):
            print(f"    organizer: {e['organizer']}")

    print(f"\n{len(events)} event(s)")


if __name__ == "__main__":
    main()
