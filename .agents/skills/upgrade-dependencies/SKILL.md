---
name: upgrade-dependencies
description: Use when inventorying, checking, verifying, or upgrading dependencies, lockfiles, package-manager metadata, GitHub Actions, Terraform providers, or container image references in this repository. Reach this skill before any dependency change or download, including indirect installs and no-change verification.
---

# Maintain Dependencies

Use the workflow in this skill for every dependency inventory, check, verification, and upgrade. This model-invoked skill stays discoverable; dependency-security policy is mandatory and cannot be disabled. Its full policy is in [Dependency Security Policy](../../rules/dependency-security.md). This skill contains the execution sequence and links to deeper references for ecosystem procedures, delivery, and verification.

## 1. Establish scope and ownership

1. At the start of the run, record one UTC start time and compute a single cutoff exactly seven days (`7 * 24` hours) earlier. Reuse it for every ecosystem, package, artifact, host, and retry; artifact publication/upload time must be at or before it. Do not add a second cooldown.
2. Confirm the requested change, allowed package/ecosystem scope, whether mutation is authorized, and intended validation. Inventory/check/verify, documentation-only, dry-run, and no-change requests make no repository or remote mutations.
3. Read the dependency-security policy and identify every affected ecosystem and source of truth. Before invoking tools, check required tools and helpers are available, including user-installed Socket Firewall Free (`sfw`) for public downloads. Missing tools, metadata, or evidence are blocked prerequisites; in unattended work, report the blocker and do not wait for interaction or invent helper flags. Use only helper arguments documented by its CLI.
4. For mutation, confirm clean local/remote ownership before editing: use the single rolling dependency-upgrade branch, PR, and Jira Story, establish remote ownership and a fresh base, preserve unrelated work, and publish only by a normal non-force update. Follow [Delivery](references/delivery.md); ambiguous ownership or a dirty/unowned work area blocks writes. Capture fresh remote evidence in a delivery snapshot and run `python3 .agents/skills/upgrade-dependencies/scripts/delivery.py --input SNAPSHOT.json --json` before delivery actions. The helper is a read-only decision aid, not an ownership verifier.
5. Read the relevant ecosystem reference only for this task's affected package managers and sources. Review documented Opik, LiteLLM, and Pydantic compatibility constraints and preserve the exact approved OpenTelemetry prereleases recorded in policy; do not infer or broaden an exception.

**Done:** the authorized scope, shared UTC cutoff, required tools, relevant manifests/locks, current ownership, and applicable policy exceptions are known; no mutation has happened outside the authorized scope.

## 2. Inventory and decide

1. Run `just dependency-inventory` to establish the dependency set and recorded versions across supported ecosystems. Structured report examples are `just dependency-inventory --json`, `just dependency-check --json`, and `just dependency-verify --json`. A missing helper remains a blocked prerequisite, not evidence that these commands ran. Use its ordinary `*args` passthrough only for documented `dependencies.py inventory` arguments; never guess flags.
2. Run `just dependency-check` to identify in-scope updates against fresh metadata. Select the latest stable, non-yanked compatible release, subject to the shared cutoff and ecosystem compatibility constraints. Compare inventory, check, and later verification evidence against that same cutoff. Use only documented helper arguments; do not invent a cutoff flag. If the helper's documented output cannot establish metadata timestamps, artifact-age evidence, or consistency with the run cutoff, report the affected result blocked rather than infer success.
   Missing optional `Requires-Python` metadata may be supplemented by native wheel-only resolution and the full offline suite for the tested interpreter, as defined in policy. Preserve the metadata-only result as unproven, record the native evidence separately, disclose untested runtimes, and keep delivery draft. Missing or invalid age, hash, or Socket evidence is never replaced by a passing test.
3. When GitHub authentication permits it, inspect current open Dependabot alerts to prioritize eligible security fixes. Match their affected ranges to the actual locked versions. A patched version must still pass cooldown, integrity, Socket, and compatibility gates. Report a security fix blocked by an upstream constraint explicitly; a successful upgrade of other packages does not resolve that alert. Never force an incompatible override or claim Socket Free checks all known vulnerabilities.
4. Target only the requested dependency or independently justified package set. Treat major upgrades as explicit, bounded migrations: read upstream migration guidance, adjust only the relevant version constraint/pin and required callers, and test that package before another major migration. Record unavailable metadata, unsupported sources, or guard coverage gaps as blocked evidence, not permission to guess. If no candidate qualifies, report no change and continue to fresh verification.

**Done:** every in-scope package has a recorded candidate or a precise blocked/no-update reason, and no unrelated upgrade has entered the batch.

## 3. Apply authorized changes

1. Before any package-manager operation that can download, meet the [Socket Firewall Free prerequisites](../../rules/dependency-security.md#2-guard-downloads-with-socket-firewall-free). Route public downloads through the repository guard. Use a new isolated download/cache or the documented cache-disabled recipe. Keep TLS verification, first-index selection, and the one shared UTC cutoff intact; verify resolved and build artifact age before any build-code execution, otherwise block that execution.
2. Apply each independent package batch atomically, updating its declaration, required configuration, and lockfile together. Use only the relevant manager's targeted procedure in [Ecosystems](references/ecosystems.md). Never perform a broad refresh to pick up an unrelated candidate.
3. If a batch fails, preserve completed independent batches and their evidence. Revert or repair only the failing batch's files, then continue with independent batches that remain authorized. Do not discard successful updates because a separate package is blocked.
4. After each successful batch, run focused tests and inspect the manifest/lock diff. Preserve all non-host platform lock entries and unrelated pins. Never install dependencies to make a check pass without the guard.

**Done:** every authorized batch is either a coherent manifest-plus-lock update with focused evidence or an isolated blocked result; independent successful batches remain intact.

## 4. Verify every run

Run `just dependency-verify` on every invocation, including a dry run, a no-change result, or a partially blocked upgrade. It must attempt fresh verification of every inventory version, including non-host locked versions, not merely changed packages. Where supported, use a non-executing fresh download/hash procedure; distinguish per-version evidence from coverage of every platform-specific artifact. A host-only fetch is not full artifact/platform verification. No repository or remote mutation is allowed for dry-run or no-change work, but fresh network verification still occurs. Keep user caches intact and use the helper's documented fresh isolated/cache-disabled procedure. Do not invent helper flags, and confirm inventory, check, and verification evidence use the same run cutoff.

Treat any Socket warning or error, suspected malware, security or network failure, blocked request, or unobserved fetch as a failure, even if the package manager exits zero. Socket Free may permit unknown or unscanned versions under its accepted filtering limitation. Record an observed supported download without warnings/errors as passed filtering only, not a completed scan or proof of safety. Missing downloads, age evidence, or version coverage remain blocked; unsupported sources are not Socket coverage. A run passes only when all required verification is clean and the exact unverified scope is reported; unresolved live verification gaps block completion and keep the proposed PR in draft.

Complete offline validation sequentially, not concurrently: run the repository's documented lint, offline test, and strict documentation checks, plus the guarded tool and sync tests:

```sh
python3 scripts/dependency_command.py -- uv run --no-sync pytest scripts/dependency_command_test.py scripts/sync_env_test.py
```

Run dependency-helper tests only if an existing test suite is present; never invent a test path. Do not run scripts concurrently. Live service checks, deployment, scheduler setup, and paid-model checks are not automatic validation.

**Done:** fresh verification evidence covers every inventoried version to the extent supported, every gap and failure is explicit, and no claim exceeds what the guard observed.

## 5. Deliver one rolling change

Only a mutating dependency-upgrade invocation authorizes adding its approved batches to the established rolling branch, PR, and Story. It never authorizes unrelated updates or overwriting an existing owner. Inventory/check/verify-only, documentation-only, dry-run, and no-change invocations do not authorize commits, Story/PR changes, or pushes.

The final report states changed dependencies and files, exact commands and results, the shared UTC cutoff, observed artifact/version scope, Socket findings and gaps, host/platform limits, focused tests, and the rolling branch/PR/Story status when mutation was authorized. Say “blocked” where evidence is incomplete; never substitute a passing status for unknown coverage.

## References

- [Ecosystem procedures](references/ecosystems.md)
- [Delivery and remote ownership](references/delivery.md)
- [Read-only delivery decision helper](references/delivery.md#deterministic-delivery-decision)
- [Verification evidence and gaps](references/verification.md)
- [Dependency Security Policy](../../rules/dependency-security.md)
