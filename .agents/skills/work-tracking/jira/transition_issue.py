#!/usr/bin/env python3
"""List or apply workflow transitions on a Jira issue.

Usage:
  python3 transition_issue.py AIP-339 --list
  python3 transition_issue.py AIP-339 --transition-id 101
"""

import argparse
import json

from jira_client import get, post


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("key")
    parser.add_argument("--list", action="store_true", help="List available transitions")
    parser.add_argument("--transition-id", help="Apply this transition ID (see --list for names, e.g. 101 = Done)")
    args = parser.parse_args()

    if args.list or not args.transition_id:
        data = get(f"/rest/api/2/issue/{args.key}/transitions")
        for t in data.get("transitions", []):
            print(f"{t['id']:>5}  {t['name']:<20} -> {t['to']['name']}")
        return

    post(f"/rest/api/2/issue/{args.key}/transitions", {"transition": {"id": args.transition_id}})
    print(f"Transitioned {args.key} via transition {args.transition_id}")


if __name__ == "__main__":
    main()
