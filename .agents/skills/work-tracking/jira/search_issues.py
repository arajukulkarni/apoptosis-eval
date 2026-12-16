#!/usr/bin/env python3
"""Read-only: search Jira issues with JQL.

Usage:
  python3 search_issues.py "project = AIP AND issuetype = Epic AND parent = PK-5824"
  python3 search_issues.py "project = AIP" --fields summary,status,parent --max-results 50
  # paginate: pass the previous response's nextPageToken
  python3 search_issues.py "project = AIP" --page-token "ChUjU3Ry..."
"""

import argparse
import json

from jira_client import get


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("jql")
    parser.add_argument("--fields", default="summary,status,issuetype,parent", help="comma-separated field list")
    parser.add_argument("--max-results", type=int, default=50)
    parser.add_argument("--page-token", help="value of a prior response's nextPageToken, for pagination")
    args = parser.parse_args()

    params = {
        "jql": args.jql,
        "fields": args.fields,
        "maxResults": args.max_results,
    }
    if args.page_token:
        params["nextPageToken"] = args.page_token

    # /rest/api/2/search and /rest/api/3/search are deprecated (410 Gone) -
    # the replacement lives only under v3, and paginates via nextPageToken
    # (not startAt/total - the response won't include a total count).
    data = get("/rest/api/3/search/jql", params=params)
    print(json.dumps(data, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
