#!/usr/bin/env python3
"""List non-closed issues under epics beneath a Jira parent issue.

By default, list non-closed child issues under AIP epics whose parent is
PK-5824. Uses the Work Tracking Jira client and is read-only.

Usage:
  python3 .agents/skills/work-tracking/jira/list_open_descendants.py
  python3 .agents/skills/work-tracking/jira/list_open_descendants.py --parent PK-5824 --project AIP
"""

from __future__ import annotations

import argparse
import re
import sys
from typing import Any

from jira_client import get

PAGE_SIZE = 100
ISSUE_KEY_RE = re.compile(r"^[A-Z][A-Z0-9]+-\d+$")


def search_issues(jql: str, fields: str) -> list[dict[str, Any]]:
    """Fetch every page of a Jira JQL search."""
    issues: list[dict[str, Any]] = []
    page_token = None
    while True:
        params: dict[str, Any] = {
            "jql": jql,
            "fields": fields,
            "maxResults": PAGE_SIZE,
        }
        if page_token:
            params["nextPageToken"] = page_token
        response = get("/rest/api/3/search/jql", params=params)
        issues.extend(response.get("issues", []))
        page_token = response.get("nextPageToken")
        if not page_token:
            return issues


def issue_status_category(issue: dict[str, Any]) -> str:
    fields = issue.get("fields") or {}
    status = fields.get("status") or {}
    category = status.get("statusCategory") or {}
    return str(category.get("key", "")).lower()


def markdown_report(parent_key: str, project: str, issues: list[dict[str, Any]]) -> str:
    rows = [
        f"Open Jira tickets beneath `{parent_key}` (project `{project}`)",
        "",
        "| Ticket | Summary | Status | Parent epic |",
        "|---|---|---|---|",
    ]
    if not issues:
        rows.append("| No open tickets found | | | |")
    for issue in issues:
        fields = issue.get("fields") or {}
        status = fields.get("status") or {}
        parent = fields.get("parent") or {}
        values = (
            issue.get("key", ""),
            fields.get("summary", ""),
            status.get("name", "Unknown"),
            parent.get("key", ""),
        )
        escaped = [str(value).replace("|", "\\|").replace("\n", " ") for value in values]
        rows.append("| " + " | ".join(escaped) + " |")
    rows.append("")
    rows.append(f"{len(issues)} open ticket(s)")
    return "\n".join(rows)


def list_open_descendants(parent_key: str, project: str) -> list[dict[str, Any]]:
    epics = search_issues(
        f'project = {project} AND issuetype = Epic AND parent = {parent_key}',
        "summary,status,issuetype,parent",
    )
    epic_keys = sorted({issue.get("key", "") for issue in epics if issue.get("key")})
    if not epic_keys:
        return []

    children: list[dict[str, Any]] = []
    for start in range(0, len(epic_keys), 50):
        keys = epic_keys[start : start + 50]
        key_list = ", ".join(keys)
        children.extend(
            search_issues(
                f"project = {project} AND parent in ({key_list})",
                "summary,status,issuetype,parent",
            )
        )

    open_issues = [issue for issue in children if issue_status_category(issue) != "done"]
    open_issues.sort(key=lambda issue: (issue.get("key", "")))
    return open_issues


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", default="PK-5824", help="parent issue containing the epics")
    parser.add_argument("--project", default="AIP", help="Jira project key for epics and child tickets")
    args = parser.parse_args()
    parent_key = args.parent.upper()
    project = args.project.upper()
    if not ISSUE_KEY_RE.fullmatch(parent_key):
        parser.error("--parent must be a Jira issue key, for example PK-5824")
    if not re.fullmatch(r"[A-Z][A-Z0-9]+", project):
        parser.error("--project must be a Jira project key, for example AIP")

    try:
        issues = list_open_descendants(parent_key, project)
    except Exception as exc:
        print(f"Jira query failed: {exc}", file=sys.stderr)
        return 1
    print(markdown_report(parent_key, project, issues))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
