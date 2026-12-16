# Dependency Upgrade Delivery Decisions

This reference is for contributors delivering an authorized dependency upgrade. It describes how to evaluate delivery evidence without granting the helper authority to verify ownership or perform actions.

## Deterministic delivery decision

Capture a JSON snapshot from freshly checked remote and tracker evidence, then run the read-only helper:

```sh
python3 .agents/skills/upgrade-dependencies/scripts/delivery.py --input SNAPSHOT.json --json
```

The snapshot must be based on fresh remote checks for branch ownership, human edits, divergence, matching pull requests, and closed or deleted-head state. A `fresh: true` value is a claim made by the snapshot author, not proof the helper obtains itself. The helper has no Git, network, or tracker integration. It is not a trusted ownership verifier, does not make changes, and cannot replace direct review of the evidence.

The JSON result contains `blockers`, `retained_batches`, `changed_member_count`, `permitted_actions`, `draft`, and `reread_required_before_commit`. Blockers describe failed requirements. Each batch is atomic: if any member is unvalidated or lacks a passing security status, that batch is excluded, while independently valid batches remain eligible. A report or dry-run, or an upgrade with no validated changed members, has no permitted mutation or external-resource action.

Live verification gaps set `draft` to `true`. Offline validation must pass for an upgrade to proceed. A failed remote, authentication, Epic, Story, or commit check blocks delivery actions. When there is no Story, the helper can permit only `create_story`, and only with confirmed authentication, a valid Epic hierarchy, fresh evidence that no matching Story exists, and no other delivery blocker. After creating it, reread the Story and rerun the helper before committing. Never infer a Story key or reuse an unverified Story.

## Snapshot contract

The input is a UTF-8 JSON object. Unknown fields are ignored. Evidence flags are explicit caller assertions. The helper checks required values and the asserted inspection timestamp's UTC format and age, but it does not independently verify that an inspection happened, corroborate remote identities or ownership, read tracker data, or verify validation and security reports. For example, this complete snapshot represents an eligible upgrade with a verified Story and a prepared commit; replace the illustrative `inspected_at` with the actual fresh inspection time:

```json
{
  "mode": "upgrade",
  "batches": [
    {
      "id": "requests",
      "members": [
        {
          "id": "requests",
          "changed": true,
          "validated": true,
          "security": "pass"
        }
      ],
      "verification_evidence": {
        "outcome": "pass",
        "metadata_mode": "production",
        "fresh": true,
        "coverage_complete": true
      }
    }
  ],
  "remote": {
    "fresh": true,
    "owned": true,
    "human_edits": false,
    "diverged": false,
    "prs_count": 1,
    "closed": false,
    "head_deleted": false,
    "reconciliation_positive_proof": false,
    "inspected_at": "2026-11-05T07:36:00+00:00",
    "repository": "jumbo/wout-commerce-agent",
    "head": "upgrade/requests",
    "base": "main",
    "expected_remote_head": "abc123",
    "reread_verified": true,
    "linked_story": {
      "key": "AIP-123"
    }
  },
  "prerequisites": {
    "auth": true,
    "epic": {
      "key": "AIP-7",
      "type": "Epic",
      "parent": "PK-5824"
    },
    "matching_story_exists": false
  },
  "story": {
    "key": "AIP-123",
    "type": "Story",
    "parent": "AIP-7",
    "adf_verified": true,
    "assignee": "verified-user",
    "assignee_verified": true,
    "points": 3,
    "points_verified": true
  },
  "validation": {
    "offline_pass": true,
    "live_gaps": []
  },
  "commit": {
    "subject": "Upgrade requests to 2.33.0",
    "body": "Update requests for compatibility.\n\nJira-ref: AIP-123"
  }
}
```

`mode` is `report`, `dry-run`, or `upgrade`. Each `batches` item has a unique `id`, a non-empty array of atomic `members`, and `verification_evidence` with `outcome: "pass"`, `metadata_mode: "production"`, `fresh: true`, and `coverage_complete: true`. Every member has a boolean `changed`, `validated: true`, and a passing `security` or `security_status` value (`pass`, `passed`, `clean`, or `clear`; boolean `true` is also accepted). A member or verification-evidence failure rejects its whole batch, while independently valid batches remain eligible. Duplicate IDs make batch identity ambiguous and block all delivery actions, including otherwise eligible retained batches.

For a meaningful upgrade, `remote` must explicitly establish `fresh: true`, `owned: true`, `human_edits: false`, `diverged: false`, a non-negative integer `prs_count` no greater than one, boolean `closed` and `head_deleted` values, an aware UTC `inspected_at` no more than five minutes old and not in the future, non-empty `repository`, `head`, `base`, and `expected_remote_head` identities, and `reread_verified: true`. The checker validates the timestamp and required values but does not compare identities or perform a remote reread. When either `closed` or `head_deleted` is true, `reconciliation_positive_proof: true` is required. If one PR exists, `remote.linked_story.key` must be present and match the verified Story. For Story creation, fresh remote evidence must also set `matching_story_exists: false`. Missing or conflicting evidence blocks delivery.

`prerequisites.auth` must be `true`, and `prerequisites.epic` must identify Epic `AIP-7` with parent `PK-5824`. When `story` is absent, fresh `remote.matching_story_exists` evidence must explicitly be `false` before the helper can permit Story creation. A supplied `story` must have an AIP Story key other than the Epic key, type `Story`, parent `AIP-7`, `adf_verified: true`, a non-empty `assignee` with `assignee_verified: true`, and a non-negative numeric `points` value with `points_verified: true`. These flags are caller assertions representing tracker readback, not independently verified by this helper.

`validation.offline_pass` must be `true`, and `validation.live_gaps` must be present as a JSON array for any meaningful upgrade. Any non-empty `validation.live_gaps` list keeps an otherwise eligible change in draft. A `commit` object is required and must include `subject` and `body`: the subject is at most 50 characters, starts with a supported imperative verb, is plain single-line text, and has no Conventional Commits prefix. The body ends in a blank-separated `Jira-ref: <verified Story key>` footer. This is the only Jira reference in the commit subject and body. Do not add an Epic reference or another Jira reference.

The helper only reports that `commit`, `push`, and `create_or_update_pr` are permitted after all applicable checks pass. When live-validation gaps exist, it can permit `commit`, a normal owned-branch `push`, and `create_draft_pr`, never non-draft publication, merging, or deployment. The branch push makes the validated changes available for a draft PR; it does not waive security, age, ownership, or offline-validation failures. The helper itself does not perform these actions. A missing Story produces at most `create_story` and sets `reread_required_before_commit` to `true`; no commit or pull request action is permitted until the new Story has been reread and verified in a new snapshot.

## Establish and recheck remote truth

Read the repository Git rules, work-tracking skill, and PR skill before acting. Authenticate the repository remote and tracker identities. Inspect local work and remote branch heads, open and closed pull requests, and matching Story records. Corroborate ownership using repository/head identity, linked Story, authorship, and commit ancestry. A local ledger is a hint, never ownership proof. Human commits or edits, another active owner, conflicting markers, or duplicate resources block writes.

Use one verified rolling branch, pull request, and Story. A closed pull request, deleted head, or divergence requires positive reconciliation from fresh remote evidence before reuse or replacement. Work in a clean isolated worktree, record its base/head and owned paths, preserve unrelated human work, and do not force-update, broadly reset, merge, or rebase over uncertain remote history. Immediately before publication, fetch or query fresh remote state and compare its head, source tip, and ownership with the reviewed snapshot. Stop if another actor moved or edited the branch or pull request. Revalidate after a safe source fast-forward. A rejected push is a blocker, never permission to force or create a competing pull request.

## Story and commit procedure

Before committing, reread the Epic and confirm AIP-7 remains an Epic under PK-5824. Find a relevant verified child Story for this work; never use the Epic as the commit reference or silently reparent an issue. If no matching Story exists, creation is permitted only after the helper says `create_story`. Create a self-contained child Story with outcome, context, scope, acceptance criteria, Definition of Done, dependencies, and sequencing as needed. Use the work-tracking ADF helper and structured ADF content, not Markdown in a plain-text field. Read the new Story back and verify its type, parent, content, assignee, and points before generating a new snapshot or committing. Missing authentication, hierarchy, or read-back proof blocks delivery.

Inspect the full staged diff and validate all retained batches before committing. Use a plain imperative subject of at most 50 characters without a Conventional Commits prefix. End the body with exactly one blank-separated `Jira-ref: <verified Story key>` footer, matching the Story in the snapshot. Search for the exact pull-request head again immediately before creation. Create or update only the verified owned rolling pull request, preserve human edits by stopping when they cannot be safely reconciled, and keep it draft while meaningful live checks remain. Do not deploy, push unrelated work, configure schedulers, or alter global settings.

## Final report

Report the run mode, start and cutoff, changed dependencies, retained and blocked batches, exact validation commands and results, security evidence and coverage gaps, remote branch/pull-request/Story identifiers when applicable, and retained resources. Report no-change without creating empty resources. Do not describe partial coverage as full verification success.

## Related

- [Dependency security policy](../../rules/dependency-security.md)
- [Dependency upgrade workflow](../SKILL.md)
