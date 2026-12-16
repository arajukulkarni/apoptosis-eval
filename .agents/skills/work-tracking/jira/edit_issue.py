#!/usr/bin/env python3
"""Edit fields on an existing Jira issue (PUT, no transition).

Usage:
  python3 edit_issue.py AIP-339 --parent AIP-337
  python3 edit_issue.py AIP-339 --story-points 2
  python3 edit_issue.py AIP-339 --additional-fields '{"labels": ["wbso"]}'
"""

import argparse
import json

from jira_client import put, validate_description


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("key")
    parser.add_argument("--summary")
    parser.add_argument("--description")
    parser.add_argument("--parent", help="Parent key, e.g. AIP-337 or PK-5824")
    parser.add_argument("--assignee-account-id")
    parser.add_argument("--story-points", type=float)
    parser.add_argument("--additional-fields", help="Raw JSON object merged into `fields`")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    fields: dict = {}
    if args.summary:
        fields["summary"] = args.summary
    if args.description:
        fields["description"] = args.description
    if args.parent:
        fields["parent"] = {"key": args.parent}
    if args.assignee_account_id:
        fields["assignee"] = {"accountId": args.assignee_account_id}
    if args.story_points is not None:
        fields["customfield_10014"] = args.story_points
    if args.additional_fields:
        fields.update(json.loads(args.additional_fields))

    if isinstance(fields.get("description"), str):
        try:
            validate_description(fields["description"])
        except ValueError as exc:
            parser.error(str(exc))

    if not fields:
        raise SystemExit("Nothing to update - pass at least one field to change.")

    payload = {"fields": fields}

    if args.dry_run:
        print(f"DRY RUN - would PUT /rest/api/2/issue/{args.key} with:")
        print(json.dumps(payload, indent=2))
        return

    put(f"/rest/api/2/issue/{args.key}", payload)
    print(f"Updated {args.key}")


if __name__ == "__main__":
    main()
