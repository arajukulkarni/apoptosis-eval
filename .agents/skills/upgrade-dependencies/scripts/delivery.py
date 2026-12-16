"""Evaluate dependency-upgrade delivery evidence without changing local or remote state."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
JIRA_KEY = re.compile(r"\b[A-Z][A-Z0-9]+-[0-9]+\b")
CONVENTIONAL_PREFIX = re.compile(
    r"^(?:build|chore|ci|docs|feat|fix|perf|refactor|revert|style|test)(?:\([^()\n]+\))?!?:",
    re.IGNORECASE,
)
IMPERATIVE_VERBS = frozenset(
    {
        "add", "adopt", "align", "allow", "apply", "bump", "build", "change", "check", "clean",
        "configure", "constrain", "correct", "declare", "drop", "enable", "enforce", "fix", "keep",
        "limit", "make", "migrate", "pin", "prevent", "raise", "refresh", "relax", "remove", "replace",
        "resolve", "restore", "revert", "run", "set", "sync", "update", "upgrade", "use", "verify",
    }
)
SECURITY_PASS_VALUES = frozenset({"pass", "passed", "clean", "clear"})


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _blocker(code: str, message: str, **details: Any) -> dict[str, Any]:
    return {"code": code, "message": message, **details}


def _security_passes(member: dict[str, Any]) -> bool:
    status = member.get("security_status", member.get("security"))
    if status is True:
        return True
    return isinstance(status, str) and status.lower() in SECURITY_PASS_VALUES


def _verification_passes(batch: dict[str, Any]) -> bool:
    evidence = _mapping(batch.get("verification_evidence"))
    return (
        evidence.get("outcome") == "pass"
        and evidence.get("metadata_mode") == "production"
        and evidence.get("fresh") is True
        and evidence.get("coverage_complete") is True
    )


def _batch_results(snapshot: dict[str, Any]) -> tuple[list[str], list[dict[str, Any]], int]:
    retained: list[str] = []
    blockers: list[dict[str, Any]] = []
    changed_count = 0
    batches = snapshot.get("batches")
    if not isinstance(batches, list):
        return retained, [_blocker("batches_invalid", "batches must be a JSON array")], changed_count

    id_counts: dict[str, int] = {}
    for raw_batch in batches:
        batch_id = _mapping(raw_batch).get("id")
        if isinstance(batch_id, str) and batch_id.strip():
            id_counts[batch_id] = id_counts.get(batch_id, 0) + 1
    duplicate_ids = {batch_id for batch_id, count in id_counts.items() if count > 1}
    for batch_id in sorted(duplicate_ids):
        blockers.append(_blocker("batch_duplicate_id", "batch ids must be unique", batch_id=batch_id))

    for index, raw_batch in enumerate(batches):
        batch = _mapping(raw_batch)
        batch_id = batch.get("id")
        if not isinstance(batch_id, str) or not batch_id.strip():
            blockers.append(_blocker("batch_invalid", "batch requires a non-empty string id", batch_index=index))
            continue
        if batch_id in duplicate_ids:
            continue

        members = batch.get("members", batch.get("atomic_members"))
        if not isinstance(members, list) or not members:
            blockers.append(_blocker("batch_invalid", "atomic batch requires at least one member", batch_id=batch_id))
            continue

        member_errors: list[str] = []
        if not _verification_passes(batch):
            member_errors.append("batch has no fresh, complete production verification report with passing outcome")
        batch_changed = False
        for member_index, raw_member in enumerate(members):
            member = _mapping(raw_member)
            member_id = member.get("id", str(member_index))
            member_label = str(member_id)
            if not isinstance(raw_member, dict):
                member_errors.append(f"member {member_label} is not an object")
                continue
            changed = member.get("changed")
            if not isinstance(changed, bool):
                member_errors.append(f"member {member_label} has no boolean changed status")
            elif changed:
                batch_changed = True
            if member.get("validated") is not True:
                member_errors.append(f"member {member_label} is not validated")
            if not _security_passes(member):
                member_errors.append(f"member {member_label} has no passing security status")

        if member_errors:
            blockers.append(
                _blocker(
                    "batch_invalid",
                    "atomic batch is not retained: " + "; ".join(member_errors),
                    batch_id=batch_id,
                )
            )
        elif batch_changed:
            retained.append(batch_id)
            changed_count += sum(1 for member in members if isinstance(member, dict) and member.get("changed") is True)

    return retained, blockers, changed_count


def _remote_blockers(remote_value: Any, story_key: str | None = None) -> list[dict[str, Any]]:
    remote = _mapping(remote_value)
    blockers: list[dict[str, Any]] = []
    if remote.get("fresh") is not True:
        blockers.append(_blocker("remote_not_fresh", "remote evidence must explicitly be fresh"))
    if remote.get("owned") is not True:
        blockers.append(_blocker("remote_ownership_unproven", "remote ownership must be unambiguous and explicitly confirmed"))
    if remote.get("human_edits") is not False:
        blockers.append(_blocker("remote_human_edits", "human edits must be ruled out explicitly"))
    if remote.get("diverged") is not False:
        blockers.append(_blocker("remote_diverged", "remote divergence must be ruled out explicitly"))

    inspected_at = remote.get("inspected_at")
    inspected: datetime | None = None
    if not isinstance(inspected_at, str):
        blockers.append(_blocker("remote_inspection_time_missing", "remote inspected_at must be an aware UTC timestamp"))
    else:
        try:
            inspected = datetime.fromisoformat(inspected_at)
        except ValueError:
            blockers.append(_blocker("remote_inspection_time_invalid", "remote inspected_at must be an aware UTC timestamp"))
        if inspected is not None:
            if inspected.tzinfo is None or inspected.utcoffset() != timedelta(0):
                blockers.append(_blocker("remote_inspection_time_invalid", "remote inspected_at must be an aware UTC timestamp"))
            else:
                now = datetime.now(UTC)
                inspected_utc = inspected.astimezone(UTC)
                if inspected_utc > now:
                    blockers.append(_blocker("remote_inspection_time_future", "remote inspected_at must not be in the future"))
                elif now - inspected_utc > timedelta(minutes=5):
                    blockers.append(_blocker("remote_inspection_stale", "remote inspected_at must be no more than five minutes old"))

    for identity in ("repository", "head", "base", "expected_remote_head"):
        value = remote.get(identity)
        if not isinstance(value, str) or not value.strip():
            blockers.append(_blocker("remote_identity_missing", f"remote {identity} identity must be a non-empty string", field=identity))
    if remote.get("reread_verified") is not True:
        blockers.append(_blocker("remote_reread_unverified", "remote reread_verified must be explicitly true"))

    prs_count = remote.get("prs_count")
    if not isinstance(prs_count, int) or isinstance(prs_count, bool) or prs_count < 0:
        blockers.append(_blocker("remote_pr_count_unproven", "remote prs_count must be a non-negative integer"))
    elif prs_count > 1:
        blockers.append(_blocker("duplicate_pull_requests", "more than one matching pull request makes ownership ambiguous"))
    elif prs_count == 1:
        linked_story = _mapping(remote.get("linked_story"))
        linked_story_key = linked_story.get("key")
        if not isinstance(linked_story_key, str) or not linked_story_key.strip():
            blockers.append(_blocker("remote_linked_story_missing", "an existing pull request requires a reread linked Story key"))
        elif story_key is not None and linked_story_key != story_key:
            blockers.append(_blocker("remote_linked_story_mismatch", "the existing pull request must link to the verified Story"))

    closed = remote.get("closed")
    head_deleted = remote.get("head_deleted")
    if not isinstance(closed, bool):
        blockers.append(_blocker("remote_closed_status_unproven", "remote closed status must be an explicit boolean"))
    if not isinstance(head_deleted, bool):
        blockers.append(_blocker("remote_head_status_unproven", "remote head_deleted status must be an explicit boolean"))
    if (closed is True or head_deleted is True) and remote.get("reconciliation_positive_proof") is not True:
        blockers.append(
            _blocker(
                "remote_reconciliation_unproven",
                "closed or deleted-head state requires positive reconciliation proof",
            )
        )
    return blockers


def _prerequisite_blockers(value: Any) -> tuple[list[dict[str, Any]], bool]:
    prerequisites = _mapping(value)
    blockers: list[dict[str, Any]] = []
    auth_valid = prerequisites.get("auth") is True
    if not auth_valid:
        blockers.append(_blocker("tracker_auth_missing", "tracker authentication must be confirmed"))

    epic = _mapping(prerequisites.get("epic"))
    epic_valid = epic.get("key") == "AIP-7" and epic.get("type") == "Epic" and epic.get("parent") == "PK-5824"
    if not epic_valid:
        blockers.append(
            _blocker("epic_hierarchy_invalid", "the verified Epic must be AIP-7 with parent PK-5824 and type Epic")
        )
    return blockers, auth_valid and epic_valid


def _story_errors(value: Any) -> list[str]:
    story = _mapping(value)
    errors: list[str] = []
    key = story.get("key")
    if not isinstance(key, str) or not re.fullmatch(r"AIP-[0-9]+", key) or key == "AIP-7":
        errors.append("Story key is missing or invalid")
    if story.get("type") != "Story":
        errors.append("issue type is not Story")
    if story.get("parent") != "AIP-7":
        errors.append("parent is not AIP-7")
    if story.get("adf_verified") is not True:
        errors.append("Story ADF has not been verified")
    assignee = story.get("assignee")
    if not isinstance(assignee, str) or not assignee.strip() or story.get("assignee_verified") is not True:
        errors.append("Story assignee is missing or was not verified in the readback")
    points = story.get("points")
    if (
        not isinstance(points, (int, float))
        or isinstance(points, bool)
        or points < 0
        or story.get("points_verified") is not True
    ):
        errors.append("Story points are missing or were not verified in the readback")
    return errors


def _commit_errors(snapshot: dict[str, Any], story_key: str) -> list[str]:
    errors: list[str] = []
    if "commit" not in snapshot or not isinstance(snapshot.get("commit"), dict):
        return ["commit object is missing or invalid"]
    commit = snapshot["commit"]
    subject = commit.get("subject")
    body = commit.get("body")
    if not isinstance(subject, str) or not subject:
        errors.append("commit subject is missing")
    else:
        if subject != subject.strip() or "\n" in subject or "\r" in subject:
            errors.append("commit subject must be a single trimmed line")
        if len(subject) > 50:
            errors.append("commit subject exceeds 50 characters")
        if CONVENTIONAL_PREFIX.match(subject):
            errors.append("commit subject must not use a Conventional Commits prefix")
        first_word = re.match(r"[A-Za-z]+", subject)
        if first_word is None or first_word.group(0).lower() not in IMPERATIVE_VERBS:
            errors.append("commit subject must begin with a supported imperative verb")
        if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._+/@-]*", subject) is None or subject.endswith("."):
            errors.append("commit subject must be plain text without markup or terminal punctuation")

    if not isinstance(body, str):
        errors.append("commit body is missing")
        return errors

    normalized_body = body.replace("\r\n", "\n").rstrip("\n")
    if not normalized_body.endswith(f"\n\nJira-ref: {story_key}"):
        errors.append("commit body must end with a blank-separated Jira-ref footer for the verified Story")
    references = JIRA_KEY.findall((subject if isinstance(subject, str) else "") + "\n" + normalized_body)
    if references != [story_key]:
        errors.append("commit must contain exactly one Jira reference, matching the verified Story")
    return errors


def evaluate(snapshot: dict[str, Any]) -> dict[str, Any]:
    mode = snapshot.get("mode")
    blockers: list[dict[str, Any]] = []
    if not isinstance(mode, str) or mode not in {"report", "dry-run", "upgrade"}:
        blockers.append(_blocker("mode_invalid", "mode must be report, dry-run, or upgrade"))
        return {
            "schema_version": SCHEMA_VERSION,
            "outcome": "blocked",
            "blockers": blockers,
            "retained_batches": [],
            "changed_member_count": 0,
            "permitted_actions": [],
            "draft": False,
            "reread_required_before_commit": False,
        }

    retained, batch_blockers, changed_count = _batch_results(snapshot)
    blockers.extend(batch_blockers)
    validation = _mapping(snapshot.get("validation"))
    live_gaps = validation.get("live_gaps")
    live_gaps_valid = isinstance(live_gaps, list)
    draft = bool(live_gaps) if live_gaps_valid else False
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "mode": mode,
        "outcome": "preview" if mode in {"report", "dry-run"} else "no_changes",
        "blockers": blockers,
        "retained_batches": retained,
        "changed_member_count": changed_count,
        "permitted_actions": [],
        "draft": draft,
        "reread_required_before_commit": False,
    }

    if mode != "upgrade":
        return result

    ambiguous_batch_identity = any(blocker.get("code") == "batch_duplicate_id" for blocker in batch_blockers)
    if changed_count == 0:
        if ambiguous_batch_identity:
            result["outcome"] = "blocked"
        return result

    global_blockers: list[dict[str, Any]] = []
    story_hint = _mapping(snapshot.get("story")).get("key")
    remote_story_key = story_hint if isinstance(story_hint, str) else None
    global_blockers.extend(_remote_blockers(snapshot.get("remote"), remote_story_key))
    if ambiguous_batch_identity:
        global_blockers.append(_blocker("batch_identity_ambiguous", "duplicate batch ids block all delivery actions"))
    if validation.get("offline_pass") is not True:
        global_blockers.append(_blocker("offline_validation_failed", "offline validation must explicitly pass"))
    if not live_gaps_valid:
        global_blockers.append(_blocker("live_gaps_missing", "validation.live_gaps must be present as a JSON array"))
    prerequisite_blockers, hierarchy_valid = _prerequisite_blockers(snapshot.get("prerequisites"))
    global_blockers.extend(prerequisite_blockers)

    story_value = snapshot.get("story")
    story_missing = story_value is None
    if story_missing:
        result["reread_required_before_commit"] = True
        matching_story_exists = _mapping(snapshot.get("remote")).get("matching_story_exists")
        if matching_story_exists is True:
            global_blockers.append(
                _blocker("matching_story_already_exists", "a matching Story exists and must be reread, not duplicated")
            )
        elif matching_story_exists is not False:
            global_blockers.append(
                _blocker("matching_story_absence_unproven", "fresh evidence must confirm no matching Story exists")
            )
        blockers.extend(global_blockers)
        if not global_blockers and hierarchy_valid and matching_story_exists is False:
            result["permitted_actions"] = ["create_story"]
            result["outcome"] = "story_creation_permitted"
        else:
            result["outcome"] = "blocked"
        return result

    story_errors = _story_errors(story_value)
    if story_errors:
        global_blockers.append(_blocker("story_invalid", "; ".join(story_errors)))
    else:
        story_key = str(_mapping(story_value)["key"])
        global_blockers.extend(_blocker("commit_invalid", error) for error in _commit_errors(snapshot, story_key))

    blockers.extend(global_blockers)
    if global_blockers:
        result["outcome"] = "blocked"
        return result

    if draft:
        result["permitted_actions"] = ["commit", "push", "create_draft_pr"]
        result["outcome"] = "draft_permitted"
    else:
        result["permitted_actions"] = ["commit", "push", "create_or_update_pr"]
        result["outcome"] = "permitted"
    return result


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="JSON delivery-evidence snapshot")
    parser.add_argument("--json", action="store_true", help="emit the structured JSON decision")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        snapshot = json.loads(Path(args.input).read_text(encoding="utf-8"))
        if not isinstance(snapshot, dict):
            raise TypeError("snapshot top level must be a JSON object")
    except (OSError, UnicodeError, json.JSONDecodeError, TypeError) as error:
        report = {
            "schema_version": SCHEMA_VERSION,
            "outcome": "error",
            "blockers": [_blocker("input_error", str(error))],
            "retained_batches": [],
            "changed_member_count": 0,
            "permitted_actions": [],
            "draft": False,
            "reread_required_before_commit": False,
        }
        print(json.dumps(report, sort_keys=True, indent=2))
        return 2

    report = evaluate(snapshot)
    if args.json:
        print(json.dumps(report, sort_keys=True, indent=2))
    else:
        print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
