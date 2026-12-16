#!/usr/bin/env python3
"""Report Jira-ref tickets on master commits that are not Released.

The report includes Jira tickets referenced by commits reachable from master
since the saved checkpoint whose Jira status is not exactly "Released". This
intentionally includes tickets in other closed statuses such as "Closed".

The checkpoint is stored under the repository's Git directory, so it is local
and is not committed. It advances automatically through the first-parent
history only while every Jira ticket referenced by commits up to that point is
in Jira's Done status category. It stops just before the first commit whose
referenced ticket is not Done. If Jira lookup fails or a referenced issue is
missing/inaccessible, the script reports an error and does not advance the
checkpoint. On the first run, the search starts at the beginning of master.

This checks current Jira status when run. A ticket reopened after the
checkpoint has passed its commit will not be found again unless a later commit
references it. If master is rewritten so the saved checkpoint is no longer an
ancestor, the script stops and asks for the local checkpoint to be removed.

Usage:
  python3 .agents/skills/work-tracking/jira/report_unreleased_commits.py
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

from jira_client import get

FOOTER_RE = re.compile(r"^Jira-ref:\s*([A-Z][A-Z0-9]+-\d+)\s*$", re.MULTILINE)
KEY_RE = re.compile(r"^[A-Z][A-Z0-9]+-\d+$")
PAGE_SIZE = 100
JIRA_BATCH_SIZE = 50


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], text=True).strip()


def checkpoint_path() -> Path:
    return Path(git("rev-parse", "--absolute-git-dir")) / "jcode" / "jira-ref-checkpoint.json"


def load_checkpoint() -> str | None:
    path = checkpoint_path()
    if not path.exists():
        return None
    try:
        state = json.loads(path.read_text())
        commit = state["commit"]
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise RuntimeError(f"Invalid checkpoint file {path}: {exc}") from exc
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-fA-F]{40,64}", commit):
        raise RuntimeError(f"Invalid commit hash in checkpoint file {path}")
    return commit


def save_checkpoint(commit: str) -> None:
    path = checkpoint_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps({"commit": commit}, indent=2) + "\n")
    temporary.replace(path)


def verify_checkpoint(branch: str, checkpoint: str | None) -> None:
    if checkpoint is None:
        return
    try:
        git("merge-base", "--is-ancestor", checkpoint, branch)
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(
            f"Saved checkpoint {checkpoint[:12]} is not an ancestor of {branch}. "
            "After rewriting the branch, remove the local checkpoint file to rescan."
        ) from exc
def jira_keys(message: str) -> set[str]:
    return set(FOOTER_RE.findall(message))


def commits_after(branch: str, checkpoint: str | None) -> list[tuple[str, str]]:
    args = ["log", "--reverse", "--format=%H%x1f%B%x1e", branch]
    if checkpoint:
        args.append(f"^{checkpoint}")
    output = git(*args)
    commits: list[tuple[str, str]] = []
    for record in output.split("\x1e"):
        if "\x1f" not in record:
            continue
        commit, message = record.split("\x1f", 1)
        commit = commit.strip()
        if commit:
            commits.append((commit, message.strip()))
    return commits


def first_parent_segments(
    branch: str,
    checkpoint: str | None,
    parent_map: dict[str, list[str]],
) -> list[tuple[str, list[str]]]:
    """Group newly reachable commits by the first-parent commit that introduces them."""
    args = ["rev-list", "--first-parent", "--reverse", branch]
    if checkpoint:
        args.append(f"^{checkpoint}")
    boundaries = git(*args).splitlines()
    if checkpoint and boundaries and checkpoint not in parent_map.get(boundaries[0], []):
        raise RuntimeError(
            f"Saved checkpoint {checkpoint[:12]} is not on {branch}'s first-parent history. "
            "Remove the local checkpoint file to rescan."
        )

    segments: list[tuple[str, list[str]]] = []
    visited: set[str] = set()
    for boundary in boundaries:
        segment: list[str] = []
        pending = [boundary]
        while pending:
            commit = pending.pop()
            if commit in visited or commit not in parent_map:
                continue
            visited.add(commit)
            segment.append(commit)
            pending.extend(parent_map[commit])
        segments.append((boundary, segment))
    return segments


def search_jira_statuses(keys: set[str]) -> dict[str, dict[str, str]]:
    found: dict[str, dict[str, str]] = {}
    sorted_keys = sorted(keys)
    for start in range(0, len(sorted_keys), JIRA_BATCH_SIZE):
        batch = sorted_keys[start : start + JIRA_BATCH_SIZE]
        jql = "key in (" + ", ".join(batch) + ")"
        page_token = None
        while True:
            params: dict[str, Any] = {
                "jql": jql,
                "fields": "summary,status,issuetype,assignee",
                "maxResults": PAGE_SIZE,
            }
            if page_token:
                params["nextPageToken"] = page_token
            response = get("/rest/api/3/search/jql", params=params)
            for issue in response.get("issues", []):
                fields = issue.get("fields") or {}
                status = fields.get("status") or {}
                category = status.get("statusCategory") or {}
                issue_type = fields.get("issuetype") or {}
                assignee = fields.get("assignee") or {}
                found[issue["key"]] = {
                    "summary": str(fields.get("summary") or ""),
                    "issue_type": str(issue_type.get("name") or "Unknown"),
                    "assignee": str(assignee.get("displayName") or "Unassigned"),
                    "status": str(status.get("name") or "Unknown"),
                    "category": str(category.get("key") or "").lower(),
                }
            page_token = response.get("nextPageToken")
            if not page_token:
                break
    missing = keys - found.keys()
    if missing:
        raise RuntimeError(
            "Jira issues missing or inaccessible, so checkpoint was not changed: "
            + ", ".join(sorted(missing))
        )
    return found


def markdown_report(
    branch: str,
    checkpoint: str | None,
    records: dict[str, list[tuple[str, str]]],
    statuses: dict[str, dict[str, str]],
    new_checkpoint: str | None,
    blocked_commit: str | None,
) -> str:
    repository_url = "https://github.com/jumbo-supermarkten/wout-commerce-agent"
    rows = [
        f"Jira tickets not Released in commits on `{branch}`",
        "",
        f"Checked commits after `{checkpoint[:12] if checkpoint else 'repository start'}`.",
        "",
    ]
    matches = [key for key in records if statuses[key]["status"].casefold() != "released"]
    for key in sorted(matches):
        detail = statuses[key]
        ticket_link = f"[{key}](https://jumbo-supermarkten.atlassian.net/browse/{key})"
        summary = detail["summary"].replace("\n", " ")
        rows.append(
            f"- {ticket_link} **{detail['issue_type']}**: {summary} "
            f"_({detail['status']}; assigned: {detail['assignee']})_"
        )
        for sha, subject in records[key]:
            commit_link = f"[{sha[:12]}]({repository_url}/commit/{sha})"
            rows.append(f"  - {commit_link} {subject}")
    if not matches:
        rows.append("- No tickets found")
    rows.extend(["", f"{len(matches)} ticket(s) not Released."])
    if new_checkpoint and new_checkpoint != checkpoint:
        rows.append(f"Checkpoint advanced to `{new_checkpoint}`.")
    elif blocked_commit and checkpoint:
        rows.append(
            f"Checkpoint remains at `{checkpoint}`. Advancement stopped before "
            f"`{blocked_commit}` because it references a ticket not in Jira's Done category."
        )
    elif blocked_commit:
        rows.append(
            f"Checkpoint was not created. Advancement stopped before `{blocked_commit}` "
            "because it references a ticket not in Jira's Done category."
        )
    elif new_checkpoint:
        rows.append(f"Checkpoint is already at `{new_checkpoint}`; no new commits to advance through.")
    else:
        rows.append("No commits to scan; checkpoint was not changed.")
    return "\n".join(rows)


def run(branch: str) -> str:
    checkpoint = load_checkpoint()
    verify_checkpoint(branch, checkpoint)
    commit_messages = commits_after(branch, checkpoint)
    records: dict[str, list[tuple[str, str]]] = defaultdict(list)
    commit_keys: dict[str, set[str]] = {}
    for commit, message in commit_messages:
        subject = message.splitlines()[0] if message.splitlines() else "(no subject)"
        keys = jira_keys(message)
        commit_keys[commit] = keys
        for key in keys:
            records[key].append((commit, subject))

    statuses = search_jira_statuses(set(records)) if records else {}
    rev_list_args = ["rev-list", "--parents", branch]
    if checkpoint:
        rev_list_args.append(f"^{checkpoint}")
    parent_map: dict[str, list[str]] = {}
    for line in git(*rev_list_args).splitlines():
        fields = line.split()
        if fields:
            parent_map[fields[0]] = fields[1:]
    new_checkpoint = checkpoint
    blocked_commit = None
    for boundary, segment in first_parent_segments(branch, checkpoint, parent_map):
        segment_keys = {key for commit in segment for key in commit_keys.get(commit, set())}
        if any(statuses[key]["category"] != "done" for key in segment_keys):
            blocked_commit = boundary
            break
        new_checkpoint = boundary

    if new_checkpoint and new_checkpoint != checkpoint:
        save_checkpoint(new_checkpoint)
    return markdown_report(branch, checkpoint, records, statuses, new_checkpoint, blocked_commit)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        print(run("master"))
    except Exception as exc:
        print(f"Report failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
