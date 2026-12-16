#!/usr/bin/env python3
"""Update an existing Timi time entry. NOT for use until reference data / rules are confirmed.

Usage:
  python3 update_time_entry.py --id 123979 --duration-minutes 120
"""

import argparse
import json

from timi_client import patch


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--id", required=True, type=int)
    parser.add_argument("--body")
    parser.add_argument("--date", help="YYYY-MM-DD")
    parser.add_argument("--duration-minutes", type=float, help="Duration in minutes (converted to seconds)")
    parser.add_argument("--project-id", type=int)
    parser.add_argument("--service-id", type=int)
    parser.add_argument("--dry-run", action="store_true", help="Print the request payload without sending it")
    args = parser.parse_args()

    data = {}
    if args.body:
        data["body"] = args.body
    if args.date:
        data["date"] = args.date
    if args.duration_minutes is not None:
        data["duration"] = int(args.duration_minutes * 60)
    if args.project_id is not None:
        data["project_id"] = args.project_id
    if args.service_id is not None:
        data["service_id"] = args.service_id

    if not data:
        raise SystemExit("Nothing to update - pass at least one field to change.")

    if args.dry_run:
        print(f"DRY RUN - would PATCH /time_entries/{args.id}.json with:")
        print(json.dumps(data, indent=2))
        return

    result = patch(f"/time_entries/{args.id}.json", data)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
