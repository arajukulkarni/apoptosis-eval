#!/usr/bin/env python3
"""Create a Jira issue. Bakes in this repo's WBSO defaults (see INSTRUCTIONS.md):
  - default project: AIP
  - default assignee: the authenticated user (unless --assignee-account-id given, or --no-assign)
  - default Story Points: 1 for Story issues (unless --story-points given, or --no-story-points)

Usage:
  python3 create_issue.py --issue-type Story --summary "Migrate application secrets" \
      --description "..." --parent AIP-337
  python3 create_issue.py --issue-type Epic --summary "AI Access" --parent PK-5824
"""

import argparse
import json

from jira_client import post, validate_description, whoami


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", default="AIP")
    parser.add_argument("--issue-type", required=True, help="Story, Task, Bug, Epic, ...")
    parser.add_argument("--summary", required=True)
    parser.add_argument("--description")
    parser.add_argument("--parent", help="Parent key, e.g. AIP-337 (Story->Epic) or PK-5824 (Epic->Parent Epic)")
    parser.add_argument("--assignee-account-id")
    parser.add_argument("--no-assign", action="store_true", help="Don't default-assign to the authenticated user")
    parser.add_argument("--story-points", type=float)
    parser.add_argument("--no-story-points", action="store_true", help="Don't default Story Points to 1")
    parser.add_argument("--additional-fields", help="Raw JSON object merged into `fields`, e.g. '{\"priority\":{\"name\":\"P2 - High\"}}'")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    fields: dict = {
        "project": {"key": args.project},
        "issuetype": {"name": args.issue_type},
        "summary": args.summary,
    }
    if args.description:
        fields["description"] = args.description
    if args.parent:
        fields["parent"] = {"key": args.parent}

    if args.assignee_account_id:
        fields["assignee"] = {"accountId": args.assignee_account_id}
    elif not args.no_assign:
        fields["assignee"] = {"accountId": whoami()["accountId"]}

    if args.story_points is not None:
        fields["customfield_10014"] = args.story_points
    elif not args.no_story_points and args.issue_type.lower() == "story":
        fields["customfield_10014"] = 1

    if args.additional_fields:
        fields.update(json.loads(args.additional_fields))

    if isinstance(fields.get("description"), str):
        try:
            validate_description(fields["description"])
        except ValueError as exc:
            parser.error(str(exc))

    payload = {"fields": fields}

    if args.dry_run:
        print("DRY RUN - would POST /rest/api/2/issue with:")
        print(json.dumps(payload, indent=2))
        return

    result = post("/rest/api/2/issue", payload)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
