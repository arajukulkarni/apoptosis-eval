#!/usr/bin/env python3
"""Read-only: list logged Timi time entries, with optional filters.

Usage:
  python3 list_time_entries.py [--date YYYY-MM-DD] [--start-date YYYY-MM-DD] [--end-date YYYY-MM-DD]
                                [--project-id ID] [--service-id ID] [--client-id ID] [--page N]
"""

import argparse
import json

from timi_client import get


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date")
    parser.add_argument("--start-date")
    parser.add_argument("--end-date")
    parser.add_argument("--project-id")
    parser.add_argument("--service-id")
    parser.add_argument("--client-id")
    parser.add_argument("--page", type=int, default=1)
    args = parser.parse_args()

    params = {}
    if args.date:
        params["date"] = args.date
    if args.start_date:
        params["start_date"] = args.start_date
    if args.end_date:
        params["end_date"] = args.end_date
    if args.project_id:
        params["project_ids"] = args.project_id
    if args.service_id:
        params["service_ids"] = args.service_id
    if args.client_id:
        params["client_ids"] = args.client_id
    params["page"] = args.page

    data = get("/time_entries.json", params=params)
    print(json.dumps(data, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
