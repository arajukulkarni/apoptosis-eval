#!/usr/bin/env python3
"""Read-only: get a single Jira issue.

Usage:
  python3 get_issue.py AIP-339
  python3 get_issue.py AIP-339 --fields summary,description,parent,customfield_10014
"""

import argparse
import json

from jira_client import get


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("key")
    parser.add_argument("--fields", help="comma-separated field list (default: all)")
    args = parser.parse_args()

    params = {"fields": args.fields} if args.fields else None
    data = get(f"/rest/api/2/issue/{args.key}", params=params)
    print(json.dumps(data, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
