from __future__ import annotations

import json
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

SCRIPT = Path(__file__).with_name("delivery.py")


def _snapshot(**overrides):
    snapshot = {
        "mode": "upgrade",
        "batches": [
            {
                "id": "requests",
                "members": [{"id": "requests", "changed": True, "validated": True, "security": "pass"}],
                "verification_evidence": {
                    "outcome": "pass",
                    "metadata_mode": "production",
                    "fresh": True,
                    "coverage_complete": True,
                },
            }
        ],
        "remote": {
            "fresh": True,
            "owned": True,
            "human_edits": False,
            "diverged": False,
            "prs_count": 1,
            "closed": False,
            "head_deleted": False,
            "reconciliation_positive_proof": False,
            "inspected_at": datetime.now(UTC).isoformat(),
            "repository": "jumbo/wout-commerce-agent",
            "head": "upgrade/requests",
            "base": "main",
            "expected_remote_head": "abc123",
            "reread_verified": True,
            "linked_story": {"key": "AIP-123"},
        },
        "prerequisites": {
            "auth": True,
            "epic": {"key": "AIP-7", "type": "Epic", "parent": "PK-5824"},
            "matching_story_exists": False,
        },
        "story": {
            "key": "AIP-123",
            "type": "Story",
            "parent": "AIP-7",
            "adf_verified": True,
            "assignee": "verified-user",
            "assignee_verified": True,
            "points": 3,
            "points_verified": True,
        },
        "validation": {"offline_pass": True, "live_gaps": []},
        "commit": {
            "subject": "Upgrade requests to 2.33.0",
            "body": "Update requests for compatibility.\n\nJira-ref: AIP-123",
        },
    }
    snapshot.update(overrides)
    return snapshot


def _run(tmp_path: Path, snapshot: dict) -> dict:
    input_path = tmp_path / "snapshot.json"
    input_path.write_text(json.dumps(snapshot), encoding="utf-8")
    completed = subprocess.run(
        [sys.executable, str(SCRIPT), "--input", str(input_path), "--json"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr
    return json.loads(completed.stdout)


def _codes(report: dict) -> set[str]:
    return {blocker["code"] for blocker in report["blockers"]}


def test_preview_modes_and_zero_changes_never_permit_actions(tmp_path):
    for mode in ("report", "dry-run"):
        report = _run(tmp_path, _snapshot(mode=mode))
        assert report["permitted_actions"] == []
        assert report["retained_batches"] == ["requests"]

    unchanged = _snapshot(
        batches=[
            {
                "id": "unchanged",
                "members": [{"id": "locked", "changed": False, "validated": True, "security": "pass"}],
                "verification_evidence": {
                    "outcome": "pass",
                    "metadata_mode": "production",
                    "fresh": True,
                    "coverage_complete": True,
                },
            }
        ]
    )
    report = _run(tmp_path, unchanged)
    assert report["changed_member_count"] == 0
    assert report["retained_batches"] == []
    assert report["permitted_actions"] == []


def test_invalid_atomic_batch_is_dropped_without_losing_independent_valid_batch(tmp_path):
    snapshot = _snapshot(
        batches=[
            {
                "id": "failed",
                "members": [
                    {"id": "one", "changed": True, "validated": True, "security": "pass"},
                    {"id": "two", "changed": True, "validated": False, "security": "blocked"},
                ],
                "verification_evidence": {
                    "outcome": "pass", "metadata_mode": "production", "fresh": True, "coverage_complete": True
                },
            },
            {
                "id": "kept",
                "members": [{"id": "three", "changed": True, "validated": True, "security": "clean"}],
                "verification_evidence": {
                    "outcome": "pass",
                    "metadata_mode": "production",
                    "fresh": True,
                    "coverage_complete": True,
                },
            },
        ]
    )
    report = _run(tmp_path, snapshot)
    assert report["retained_batches"] == ["kept"]
    assert report["changed_member_count"] == 1
    assert "batch_invalid" in _codes(report)
    assert report["permitted_actions"] == ["commit", "push", "create_or_update_pr"]


def test_healthy_upgrade_permits_delivery_actions(tmp_path):
    report = _run(tmp_path, _snapshot())
    assert report["outcome"] == "permitted"
    assert report["permitted_actions"] == ["commit", "push", "create_or_update_pr"]
    assert report["draft"] is False
    assert report["blockers"] == []


def test_remote_safety_evidence_blocks_delivery(tmp_path):
    cases = [
        ({"fresh": False}, "remote_not_fresh"),
        ({"owned": False}, "remote_ownership_unproven"),
        ({"human_edits": True}, "remote_human_edits"),
        ({"diverged": True}, "remote_diverged"),
        ({"prs_count": 2}, "duplicate_pull_requests"),
        ({"closed": True}, "remote_reconciliation_unproven"),
        ({"head_deleted": True}, "remote_reconciliation_unproven"),
        ({"inspected_at": (datetime.now(UTC) - timedelta(minutes=6)).isoformat()}, "remote_inspection_stale"),
        ({"inspected_at": (datetime.now(UTC) + timedelta(minutes=1)).isoformat()}, "remote_inspection_time_future"),
        ({"inspected_at": "not-a-time"}, "remote_inspection_time_invalid"),
        ({"inspected_at": "2026-11-05T08:30:00"}, "remote_inspection_time_invalid"),
        ({"repository": ""}, "remote_identity_missing"),
        ({"expected_remote_head": None}, "remote_identity_missing"),
        ({"reread_verified": False}, "remote_reread_unverified"),
        ({"linked_story": {}}, "remote_linked_story_missing"),
    ]
    for changes, expected in cases:
        snapshot = _snapshot(remote={**_snapshot()["remote"], **changes})
        report = _run(tmp_path, snapshot)
        assert expected in _codes(report)
        assert report["permitted_actions"] == []


def test_closed_or_deleted_remote_requires_and_accepts_positive_reconciliation(tmp_path):
    remote = {**_snapshot()["remote"], "closed": True, "head_deleted": True, "reconciliation_positive_proof": True}
    report = _run(tmp_path, _snapshot(remote=remote))
    assert "remote_reconciliation_unproven" not in _codes(report)
    assert report["permitted_actions"] == ["commit", "push", "create_or_update_pr"]


def test_tracker_hierarchy_and_offline_validation_are_required(tmp_path):
    snapshot = _snapshot(
        prerequisites={"auth": False, "epic": {"key": "PK-5824", "type": "Epic", "parent": "AIP-7"}},
        validation={"offline_pass": False, "live_gaps": []},
    )
    report = _run(tmp_path, snapshot)
    assert {"tracker_auth_missing", "epic_hierarchy_invalid", "offline_validation_failed"} <= _codes(report)
    assert report["permitted_actions"] == []


def test_missing_story_allows_only_story_creation_and_requires_reread(tmp_path):
    prerequisites = {"auth": True, "epic": {"key": "AIP-7", "type": "Epic", "parent": "PK-5824"}}
    remote = {**_snapshot()["remote"], "matching_story_exists": False}
    report = _run(tmp_path, _snapshot(story=None, prerequisites=prerequisites, remote=remote))
    assert report["permitted_actions"] == ["create_story"]
    assert report["reread_required_before_commit"] is True
    assert report["outcome"] == "story_creation_permitted"


def test_story_creation_requires_auth_valid_epic_and_proven_absence(tmp_path):
    prerequisites = {"auth": True, "epic": {"key": "AIP-7", "type": "Epic", "parent": "PK-5824"}}
    remote = {**_snapshot()["remote"], "matching_story_exists": True}
    report = _run(tmp_path, _snapshot(story=None, prerequisites=prerequisites, remote=remote))
    assert "matching_story_already_exists" in _codes(report)
    assert report["permitted_actions"] == []

    remote = _snapshot()["remote"]
    report = _run(tmp_path, _snapshot(story=None, prerequisites=prerequisites, remote=remote))
    assert "matching_story_absence_unproven" in _codes(report)
    assert report["permitted_actions"] == []


def test_missing_live_gaps_and_commit_block_delivery(tmp_path):
    missing_gaps = _snapshot(validation={"offline_pass": True})
    report = _run(tmp_path, missing_gaps)
    assert "live_gaps_missing" in _codes(report)
    assert report["permitted_actions"] == []

    missing_commit = _snapshot()
    missing_commit.pop("commit")
    for snapshot in (missing_commit, _snapshot(commit=None)):
        report = _run(tmp_path, snapshot)
        assert "commit_invalid" in _codes(report)
        assert report["permitted_actions"] == []

    malformed_gaps = _run(tmp_path, _snapshot(validation={"offline_pass": True, "live_gaps": "none"}))
    assert "live_gaps_missing" in _codes(malformed_gaps)
    assert malformed_gaps["permitted_actions"] == []


def test_batch_verification_evidence_must_be_fresh_complete_production_pass(tmp_path):
    invalid_evidence = [
        None,
        {},
        {"outcome": "fail", "metadata_mode": "production", "fresh": True, "coverage_complete": True},
        {"outcome": "pass", "metadata_mode": "synthetic", "fresh": True, "coverage_complete": True},
        {"outcome": "pass", "metadata_mode": "production", "fresh": False, "coverage_complete": True},
        {"outcome": "pass", "metadata_mode": "production", "fresh": True, "coverage_complete": False},
    ]
    for evidence in invalid_evidence:
        batch = {**_snapshot()["batches"][0], "verification_evidence": evidence}
        report = _run(tmp_path, _snapshot(batches=[batch]))
        assert report["retained_batches"] == []
        assert "batch_invalid" in _codes(report)
        assert report["permitted_actions"] == []


def test_duplicate_batch_ids_block_all_delivery_but_unique_independent_batches_remain(tmp_path):
    original = _snapshot()["batches"][0]
    duplicate_batches = [
        original,
        {**original, "members": [{"id": "different", "changed": False, "validated": True, "security": "pass"}]},
    ]
    report = _run(tmp_path, _snapshot(batches=duplicate_batches))
    assert "batch_duplicate_id" in _codes(report)
    assert report["permitted_actions"] == []
    assert report["outcome"] == "blocked"

    independent = {
        "id": "independent",
        "members": [{"id": "kept", "changed": True, "validated": True, "security": "pass"}],
        "verification_evidence": {
            "outcome": "pass", "metadata_mode": "production", "fresh": True, "coverage_complete": True
        },
    }
    report = _run(tmp_path, _snapshot(batches=[*duplicate_batches, independent]))
    assert report["retained_batches"] == ["independent"]
    assert report["permitted_actions"] == []
    assert report["outcome"] == "blocked"


def test_existing_pr_story_link_must_match_story_readback(tmp_path):
    remote = {**_snapshot()["remote"], "linked_story": {"key": "AIP-124"}}
    report = _run(tmp_path, _snapshot(remote=remote))
    assert "remote_linked_story_mismatch" in _codes(report)
    assert report["permitted_actions"] == []


def test_story_assignee_and_points_require_verified_readback(tmp_path):
    for changes in (
        {"assignee": "", "assignee_verified": True},
        {"assignee": "verified-user", "assignee_verified": False},
        {"points": 3, "points_verified": False},
        {"points": None, "points_verified": True},
    ):
        story = {**_snapshot()["story"], **changes}
        report = _run(tmp_path, _snapshot(story=story))
        assert "story_invalid" in _codes(report)
        assert report["permitted_actions"] == []


def test_live_gaps_keep_delivery_draft(tmp_path):
    report = _run(tmp_path, _snapshot(validation={"offline_pass": True, "live_gaps": ["one platform artifact"]}))
    assert report["draft"] is True
    assert report["permitted_actions"] == ["commit", "push", "create_draft_pr"]


def test_commit_subject_and_story_footer_are_checked(tmp_path):
    valid = _run(tmp_path, _snapshot())
    assert valid["permitted_actions"]

    invalid_commits = [
        {"subject": "feat: upgrade requests", "body": "Update requests.\n\nJira-ref: AIP-123"},
        {"subject": "Upgraded requests to the next compatible version", "body": "Update requests.\n\nJira-ref: AIP-123"},
        {"subject": "Upgrade requests to 2.33.0", "body": "Update requests.\nJira-ref: AIP-123"},
        {"subject": "Upgrade requests to 2.33.0", "body": "Update requests.\n\nJira-ref: AIP-7"},
        {"subject": "Upgrade requests to 2.33.0", "body": "Update requests.\n\nJira-ref: AIP-123\nJira-ref: AIP-123"},
        {"subject": "Upgrade requests to 2.33.0", "body": "Update requests.\n\nJira-ref: AIP-123 and PK-5824"},
        {"subject": "Upgrade requests to 2.33.0", "body": "AIP-123 is the Story.\n\nJira-ref: AIP-123"},
        {"subject": "Upgrade requests to a newer compatible release before changing any unrelated package", "body": "Update requests.\n\nJira-ref: AIP-123"},
    ]
    for commit in invalid_commits:
        report = _run(tmp_path, _snapshot(commit=commit))
        assert "commit_invalid" in _codes(report)
        assert report["permitted_actions"] == []

    epic_footer = _run(
        tmp_path,
        _snapshot(commit={"subject": "Upgrade requests to 2.33.0", "body": "Update requests.\n\nAIP-7"}),
    )
    assert "commit_invalid" in _codes(epic_footer)


def test_draft_permits_branch_push_but_not_non_draft_publication(tmp_path):
    report = _run(tmp_path, _snapshot(validation={"offline_pass": True, "live_gaps": ["live gap"]}))
    assert "push" in report["permitted_actions"]
    assert "create_draft_pr" in report["permitted_actions"]
    assert "create_or_update_pr" not in report["permitted_actions"]


def test_draft_does_not_bypass_failed_security_evidence(tmp_path):
    snapshot = _snapshot(validation={"offline_pass": True, "live_gaps": ["live gap"]})
    snapshot["batches"][0]["members"][0]["security"] = "blocked"
    report = _run(tmp_path, snapshot)
    assert report["permitted_actions"] == []


def test_story_must_be_a_verified_child_story(tmp_path):
    story = {"key": "AIP-124", "type": "Epic", "parent": "PK-5824", "adf_verified": False}
    report = _run(tmp_path, _snapshot(story=story))
    assert "story_invalid" in _codes(report)
    assert report["permitted_actions"] == []


def test_public_cli_does_not_mutate_source_or_external_sentinels(tmp_path):
    source_sentinel = tmp_path / "source-sentinel.txt"
    remote_sentinel = tmp_path / "external-sentinel.txt"
    source_sentinel.write_text("source remains unchanged\n", encoding="utf-8")
    remote_sentinel.write_text("remote remains unchanged\n", encoding="utf-8")
    before = (source_sentinel.read_bytes(), remote_sentinel.read_bytes())

    report = _run(
        tmp_path,
        _snapshot(sentinels=[str(source_sentinel), str(remote_sentinel)]),
    )

    assert report["permitted_actions"] == ["commit", "push", "create_or_update_pr"]
    assert (source_sentinel.read_bytes(), remote_sentinel.read_bytes()) == before
