# Dependency Security Policy

This rule is authoritative for dependency selection, lockfiles, dependency installation and every command that may implicitly download packages. Apply it to Python and to public pip, uv, npm, yarn, pnpm and Cargo downloads. It covers declared dependencies, transitive dependencies and tooling dependencies. Use the [dependency-upgrade skill](../skills/upgrade-dependencies/SKILL.md) for its model-invoked inventory, check, verification and authorized update workflow, including GitHub Actions, Terraform providers and image references. Get development-machine prerequisites, guarded installation, and `.env` configuration from [Set Up Your Dev Machine](../../commerce-agent/docs/how-to/set-up-your-dev-machine.md).

Contributor procedures and recipe details are in `agent-platform/docs/contribute/how-to/maintain-dependencies.md`; the Commerce companion is `commerce-agent/docs/how-to/maintain-dependencies.md`. These pages defer to this rule for security controls and exceptions.

## 1. Select dependencies from fresh metadata

- Resolve against fresh package-index metadata. Select the latest stable, non-yanked release that satisfies the declared constraints and is compatible with the target environment. Do not pin an older candidate merely because it is already cached or present in an old lockfile.
- Every Python distribution artifact used in a resolution must have been uploaded at least seven full days before one shared UTC cutoff for that entire resolution. Use the same cutoff for all direct and transitive packages and artifacts. Do not move the cutoff per package, host or retry.
- The root `pyproject.toml` expresses the default Python gate as `exclude-newer = "7 days"`, rejects prereleases with `prerelease = "disallow"`, and keeps uv's default first-index selection and TLS certificate verification. Preserve these protections. Do not change the cutoff, weaken TLS, or route around the configured first index to make a resolution succeed. The only approved prerelease compatibility exception is the exact three-package OpenTelemetry constraint below; it does not change the global prerelease policy.
- Keep lockfiles synchronized with declared constraints using the guarded, locked workspace setup. Preserve lock entries and pins for non-host platforms. A host-only verification does not authorize removing or changing dependencies needed by other supported platforms.
- Review documented Pydantic, LiteLLM, and Opik compatibility constraints before changing them. Apply the same freshness and verification policy to their upgrades; change compatibility bounds only within an authorized, validated migration.
- When a publisher omits optional `Requires-Python` metadata, native wheel-only resolution and passing offline tests may establish compatibility for the tested interpreter. Record that evidence and the untested-runtime gap, and keep the PR draft. This is not a freshness or security exception: publication timestamps, integrity, and Socket checks remain mandatory, and source builds remain blocked until their required evidence is available. A metadata-only check may still report compatibility as unproven.

### Approved OpenTelemetry compatibility exception

The user approved this compatibility exception on 2026-11-05 because the stable OpenTelemetry SDK/exporter version 1.45.1 requires these beta components: `opentelemetry-semantic-conventions`, `opentelemetry-exporter-http-transport`, and `opentelemetry-exporter-otlp-common`. The root uv configuration allows prereleases only for those three names and constrains each exactly to `0.66b1`.

This is a compatibility exception, not a freshness/cooldown exception or a security exception. The seven-day artifact-age gate remains in force: no fresh artifacts are accepted, and any Socket Firewall Free warning or error remains a failure. Do not allow other prerelease packages or versions, broaden these exact constraints, or add wildcard constraints without explicit review. Remove the exception when the stable SDK/exporter no longer requires these beta components.

## 2. Guard downloads with Socket Firewall Free

Socket Firewall Free (`sfw`) is a required, user-installed prerequisite for public package downloads. Install it only from the [official Socket Firewall Free instructions](https://docs.socket.dev/docs/socket-firewall-free). Do not automatically install or update `sfw` from this repository or from a dependency command.

Run package-manager commands that may download packages through the repository guard:

```sh
python3 scripts/dependency_command.py -- uv sync --locked --all-packages --all-extras --all-groups --no-cache
python3 scripts/dependency_command.py -- pip install PACKAGE
python3 scripts/dependency_command.py -- npm install
python3 scripts/dependency_command.py -- yarn install
python3 scripts/dependency_command.py -- pnpm install
python3 scripts/dependency_command.py -- cargo fetch
```

Use the same form for other commands and managers that can trigger implicit downloads, including `uv run` when it may synchronize an environment. The `--` separates the guard arguments from the manager command. Do not invoke a dependency fetch directly, hide or filter guard output, run a failed command outside the guard, or retry with weaker network or resolver settings.

`just sync` is the contributor setup entry point. It runs a locked uv synchronization through the guard with `--no-cache`. Complete it before using the documented `UV_NO_SYNC=1` / `uv run --no-sync` developer checks. That no-sync form is only for running already-installed tools after protected setup. Never use it for an install, synchronization, dependency change, or command that needs packages downloaded. Keep the normal user caches intact; for each verification, use a fresh isolated download/cache or disable the package-manager cache, rather than relying on shared cached artifacts.

Socket Firewall Free is governed by the PolyForm Shield Free license and does not require a paid API key. Its required telemetry can include package ID, package version and machine ID, and may include the GitHub organization. This telemetry is compulsory and cannot be disabled for this Free plan. Account for that disclosure before using it.

## 3. Treat guard findings as failures

A guarded command is not successful just because its package manager returned zero. Stop and treat the command as failed if `sfw` reports a warning or error, any security or network problem, a blocked or denied request, or that it did not observe package fetch attempts. This includes an AI scan's suspected-malware warning even when the text says the package was not blocked or the manager exits successfully. Preserve the full diagnostic, do not suppress it, and do not continue with the dependency change until the issue is resolved through an explicitly approved exception or a safe package choice.

A clean run is evidence only for what the guard actually observed. Socket Firewall Free can leave unknown or unscanned packages available; availability is not a clean scan result and is not proof that an artifact is safe. Record such coverage gaps accurately. Do not describe an unknown, unscanned or permitted artifact as having passed malware scanning.

## 4. State exactly what was verified

- Start each verification with fresh metadata and a fresh isolated download/cache, or disable the package-manager cache. Do not treat an existing user cache or lockfile as fresh artifact evidence. Do not delete or replace normal user caches as part of verification.
- Record the resolved package name and version, the artifact actually fetched, the verification time/cutoff, and any guard findings or coverage gaps in the change evidence. Keep lockfile evidence separate from artifact-scan evidence.
- The package manager downloads artifacts applicable to the current host. It does not establish that every platform-specific artifact in the lockfile was downloaded or scanned. Preserve non-host lock entries and describe those artifacts as unverified by the host run.
- Do not fetch arbitrary wheels with `curl`, scan cached files and claim the lockfile was scanned, or infer artifact verification from lock metadata alone. Do not attempt arbitrary cross-platform installs or execute source distributions to force a scan. Such actions do not establish a trustworthy package-manager verification and can execute untrusted build code.
- Do not claim that one guarded host install proves all platforms, packages or artifacts are safe. Report only the exact observed scope and precise unresolved gaps.

## 5. Unsupported and private dependency sources

Terraform providers, GitHub Actions, container images, custom downloaders and private sources not actually covered by the repository guard require their native integrity controls. Verify integrity and publisher identity for the actual artifact or image that will be consumed, using a trustworthy publisher signature, checksum or provenance mechanism. A source commit, locally created image ID or creation time, or an original tag by itself is not evidence that the fetched artifact is authentic.

Keep immutable version or digest pins where available. If an upstream version tag is mutable, re-check and record current artifact identity evidence at use time, preserve the immutable pin, and explicitly state the residual accepted risk. Do not imply Socket Firewall Free scanned or authenticated an unsupported source. Record unsupported source coverage as a gap and obtain explicit approval for the residual risk before relying on it.

## 6. Exceptions

There is no fail-open path and no general security override. A freshness/cooldown exception is valid only when explicitly approved in writing for a specific ecosystem, package, and version scope, with supporting evidence, reason, approver, and expiry date recorded in the change. Expired cooldown exceptions stop applying.

A compatibility prerelease approval is not a freshness/cooldown exception. It must be explicitly approved in writing for exact package identities and versions, with supporting compatibility evidence, reason, approver, and a review/removal condition recorded in the change. It does not require a calendar expiry; remove the approval when its documented compatibility need no longer applies.

Neither kind of exception may disable the guard, change the shared freshness cutoff, weaken TLS or index selection, suppress diagnostics, or authorize unrelated dependency updates. If no current, scoped approval exists, treat the requirement as blocking and do not proceed.
