#!/usr/bin/env python3
"""Create a Timi time entry. NOT for use until reference data / rules are confirmed.

Timi has no ticket-linking field, so the convention is to put the ticket key
in `--body` (e.g. "AIP-339: migrate app secrets to GitHub Actions").

Usage:
  python3 create_time_entry.py --body "AIP-339: migrate app secrets to GitHub Actions" \
      --date 2026-09-11 --duration-minutes 90 --project-id 2 --service-id 1
"""

import argparse
import json

from timi_client import post


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--body", required=True, help="Entry description (also used for Timi's text recognition)")
    parser.add_argument("--date", help="YYYY-MM-DD")
    parser.add_argument("--duration-minutes", type=float, help="Duration in minutes (converted to seconds)")
    parser.add_argument("--project-id", type=int)
    parser.add_argument("--service-id", type=int)
    parser.add_argument("--dry-run", action="store_true", help="Print the request payload without sending it")
    args = parser.parse_args()

    data = {"body": args.body}
    if args.date:
        data["date"] = args.date
    if args.duration_minutes is not None:
        data["duration"] = int(args.duration_minutes * 60)
    if args.project_id is not None:
        data["project_id"] = args.project_id
    if args.service_id is not None:
        data["service_id"] = args.service_id

    if args.dry_run:
        print("DRY RUN - would POST /time_entries.json with:")
        print(json.dumps(data, indent=2))
        return

    result = post("/time_entries.json", data)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
