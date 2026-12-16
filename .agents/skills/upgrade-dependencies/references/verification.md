# Verification evidence and gaps

Use this reference on every dependency workflow run. `just dependency-verify` must perform fresh all-inventory verification even when no update is proposed, a dry run is requested, or an independent package batch is blocked. It may not reuse the prior run's scan as current evidence. The helper defines exact arguments; pass them through only when documented and never guess a flag.

## Fresh guarded verification

1. Record one UTC run start and cutoff equal to start minus seven full 24-hour days for all ecosystems. Require artifact publication/upload timestamps at or before that cutoff, including Python distribution reuploads. Keep the same cutoff across packages, artifacts, hosts, and retries.
2. Use fresh package-index metadata and a fresh isolated package-manager cache, or disable the manager cache. Keep normal user caches intact. Perform public downloads only through Socket Firewall Free and the repository guard. Fresh Python wheel verification uses `pip` when available and falls back to supported `pip3`; if neither is available, record a blocker and do not install or bootstrap either tool. The repository must not install or update `sfw`; its Free plan's compulsory telemetry/licensing disclosure remains applicable.
3. Attempt fresh verification of every locked version in the inventory, not only proposed changes, including versions represented only by non-host lock branches. Use a supported, non-executing fresh download/hash procedure for each version. Capture package name/version, the artifact actually fetched, manager result, guard output, timestamp/cutoff, and supported platform/host. Do not execute source distributions or build code to obtain coverage; establish build-download age before any unavoidable execution, otherwise record a gap and block it.
   Generic Python 3 wheels use the verification interpreter's minor version rather than Python 3.0. Stable-ABI wheels use a compatible interpreter at or above their ABI floor. Foreign-platform tags are preserved, and each package/artifact gets a distinct download destination.
   A wheel advertised under multiple tag aliases is downloaded once per locked occurrence, using one reported target. Other aliases do not represent different artifact bytes. Dual Python 2/3 wheels use their Python 3 target on a Python 3 runner; this does not remove independently published platform wheels from verification.
4. Preserve complete diagnostics. A zero package-manager exit is insufficient if Socket emits any warning/error, security/network issue, suspected-malware warning, denial/block, or says it observed no fetch attempts. Treat each as a failed verification. Resolve with a safe candidate or a specifically approved current exception; never suppress diagnostics or retry outside the guard.

## Coverage and blocked results

- Socket Free can permit unknown or unscanned versions; the user accepts that filtering limitation. Record a passed-filtering result only for an observed supported download without warnings/errors, never proof of completed scanning or safety. Unknown/unscanned status is a disclosed scan limitation, not permission to overlook missing downloads, age evidence, or version coverage.
- Report per-version coverage separately from per-artifact/platform coverage. A checked artifact for a version does not prove every platform artifact for that version was checked. Package managers generally fetch artifacts for the current host only; a host-only run is not full verification. Identify exact observed host artifacts and preserve non-host platform lock variants, reporting any artifacts not verified.
- Do not fetch arbitrary wheels with `curl`, scan a cache and call it fresh, or infer artifact verification from a lockfile. Do not force cross-platform installs or execute source distributions to manufacture scan coverage.
- Terraform, Actions/reusable workflows, containers, private/custom registries and other unsupported sources are outside Socket Free coverage. Use native publisher/integrity controls and trustworthy publication evidence for the actual consumed identity. Retain mutable version tags as accepted by the user, recording their current identity and retargeting risk. Preserve existing immutable references unless intentionally upgrading them.
- Run the native Terraform formatting check (`terraform fmt -check -recursive`) as part of verification when Terraform is in scope. It may expose pre-existing formatting gaps; report those and block dependency-upgrade delivery until resolved through the authorized workflow. Do not auto-format unrelated Terraform files or deploy as a response to the check.
- Keep unresolved live verification gaps as blocked results. For an authorized update, the associated PR stays draft. A partial success reports independently clean batches separately from blocked batches; never discard successful independent updates or disguise the incomplete overall result as passing.
- A missing optional `Requires-Python` field may be supplemented by native wheel-only resolution and passing offline tests for the tested interpreter. Keep the metadata-only compatibility result unproven, preserve age/hash/Socket requirements, record the native evidence separately, and disclose untested runtimes in a draft PR. Tests cannot replace missing or invalid publication or integrity evidence.

## Evidence record

Complete offline validation sequentially, never run the scripts concurrently: use the repository-documented lint, offline test, and strict documentation checks, plus the guarded dependency-command and sync tests:

```sh
python3 scripts/dependency_command.py -- uv run --no-sync pytest scripts/dependency_command_test.py scripts/sync_env_test.py
```

Run dependency-helper tests only if a test suite already exists; do not invent a test path. Do not run live paid-model checks, deploy, or configure a scheduler as validation.

For each run, report:

| Evidence | Required detail |
| --- | --- |
| Inventory | All package names, recorded and proposed versions, ecosystem, and source/lockfile. |
| Cutoff | One UTC run cutoff for all ecosystems and verified artifact age. |
| Fetch | Artifact filename or immutable identity, package version, host/platform, and whether the guard observed the fetch. |
| Socket | Full warnings/errors or clean observed result, plus any unknown/unscanned/permitted states. |
| Tests | Exact focused test and verification commands with exit status. |
| Gaps | Unverified artifacts, unsupported sources, host-only limits, network blocks, or missing metadata, with blocked/partial status. |
| Mutation | Changed manifests/locks and batch outcome; state clearly when no mutation occurred. |

Completion requires a fresh verification attempt, honest coverage accounting, and no unresolved required gap represented as clean. If verification itself is blocked, retain the diagnostics, report the last failure and exact missing evidence, and stop publication or keep its PR draft.

## Related

- [Maintain Dependencies](../SKILL.md)
- [Ecosystems](ecosystems.md)
- [Delivery](delivery.md)
- [Dependency Security Policy](../../../rules/dependency-security.md)
