# Ecosystem procedures

Read this reference for each discovered ecosystem. The helper seam is `.agents/skills/upgrade-dependencies/scripts/dependencies.py` with `inventory`, `check`, `verify`, and optional `--json`. Recipes delegate to it. Missing helpers or tools are blocked prerequisites, not successful checks. Do not invent additional CLI flags.

Use the shared recipes: inventory runs with system Python, while check and verification use the guarded, already-prepared project interpreter via `uv run --no-sync`. This makes the locked `packaging` library available without an unprotected bootstrap or reliance on shell activation.

## Inventory and evidence

Inventory root and member `pyproject.toml` files, root `uv.lock`, direct/runtime/optional/dev/docs/build requirements, transitive and non-host lock branches, and discovered Python script/tool declarations. Include Terraform core/provider constraints and locks, Actions and reusable workflow references, and `opik/compose.yml` images. Discover additional owned manifests and emit explicit findings for unsupported types. Exclude context clones, Git metadata, virtual environments, caches, generated artifacts, `.parallel-execution`, and nested worktrees. Never read real dotenv files.

Use one UTC run start and cutoff of start minus seven full 24-hour days for **all ecosystems**. Obtain fresh authoritative publication metadata, stable/yanked status and runtime/graph compatibility for existing versions and latest eligible candidates. Check current dependencies for young artifacts and security findings as well as proposed upgrades. Missing, malformed, or unverifiable evidence blocks the affected batch. Cooldown exceptions require specific explicit approval, including urgent security fixes.

PyPI can retain historical release labels that are not valid modern Python versions. Check and verification exclude those labels from upgrade candidates, record them in `excluded_candidate_versions`, and emit informational `invalid_candidate_version` findings. This does not exempt locked versions or selected candidates from valid version, publication-age, integrity, and compatibility checks. If no valid eligible candidate remains, the affected package stays blocked.

Candidate searches inspect the newest 200 stable or exactly approved releases. A long older history is not a blocker when a compatible eligible candidate is found inside that window; an exhausted window with no candidate stays blocked. Large project metadata falls back to the authoritative PyPI Simple JSON index, retaining upload timestamps, hashes, and runtime constraints. Transfers remain bounded at 5 MiB and decoded compact indexes at 16 MiB, including gzip expansion; oversized or malformed evidence remains blocked. The three existing exact OpenTelemetry approvals are considered as candidates without admitting other prereleases.

## Python workspace

1. Inspect root/member constraints and documented Pydantic, LiteLLM, Opik and OpenTelemetry compatibility reasons. Consider major versions and targeted cap/exact-pin changes, not just versions allowed by today's constraints. Preserve explicitly approved prerelease exceptions until their documented removal condition is met. Opik upgrades follow the same policy as other registry dependencies.
2. In the skill-owned worktree, change only the selected batch's constraints and necessary application/configuration/tests/docs. Resolve under the guard with a fixed cutoff. Substitute the actual cutoff and package names before executing:

   ```sh
   python3 scripts/dependency_command.py -- uv lock --exclude-newer "$CUTOFF" --upgrade-package "$PACKAGE"
   ```

   Repeat `--upgrade-package` for tightly coupled packages in the same invocation. No broad resolver refresh. `CUTOFF` is the absolute RFC 3339 UTC threshold computed once, not the current time. Native `exclude-newer = "7 days"` alone is rolling and does not freeze the run. Check each resolved distribution's upload time, including reuploads and build requirements, against that cutoff. Release/version dates alone are insufficient.
3. Validate the diff, retain all non-host branches, then perform protected locked preparation using the same cutoff:

   ```sh
   python3 scripts/dependency_command.py -- uv sync --locked --all-packages --all-extras --all-groups --exclude-newer "$CUTOFF" --no-cache
   ```

   `just sync` is the usual protected locked setup recipe. Its locked mode cannot resolve manifest changes. Do not rely on `--locked` to prevent young implicit build dependencies. Require their age evidence and protected verification before unavoidable execution, otherwise report the precise block.
4. Run focused tests and fresh all-version verification. Retain independently validated batches when a coupled migration fails. Broad redesign exceeds the targeted migration scope and is reported as compatibility-blocked.

## JavaScript and Rust if discovered

Inventory owned manifests/locks and targets. Query fresh npm registry or crates.io publication metadata against the same cutoff. Select the native manager from the existing lockfile. Use guarded targeted commands such as `python3 scripts/dependency_command.py -- pnpm update PACKAGE@VERSION`, `python3 scripts/dependency_command.py -- npm install PACKAGE@VERSION`, or `python3 scripts/dependency_command.py -- cargo update --package PACKAGE --precise VERSION` only inside an authorized batch with actual substituted identities. Yarn uses the targeted operation supported by its installed major. Preserve integrity fields and transitive branches. Native managers do not inherit uv's cooldown: validate complete resolved publication evidence before consuming results. Missing executable policy support or evidence blocks, never silently drops the ecosystem.

## Terraform core and providers

Read `terraform/` constraints and `.terraform.lock.hcl` when present. Check fresh official Terraform/provider registry release metadata, supported core/provider compatibility and actual archive publication evidence. A checksum proves integrity, not age. Missing trustworthy artifact timestamps defers the candidate. Update targeted constraints and retain checksums/platform locks. These downloads are outside Socket Free coverage.

After evidence passes, use an isolated skill-owned working/data/plugin-cache directory for `terraform init -backend=false -upgrade`, without credentials or remote backend access. This may update multiple providers, so review every diff and keep only the verified atomic batch. Use `terraform fmt -check -recursive` and `terraform validate` after protected prerequisites are available. Never run cloud-connected plan, apply, or deployment. If initialization cannot remain credential-free or offline validation prerequisites are missing, report the validation gap and keep the PR draft.

## GitHub Actions and reusable workflows

Production GitHub identity queries use the installed `gh` CLI's existing authentication and credential store. Missing access, SSO authorization, or CLI availability is reported as a blocker. Tokens are not read into agent context, command arguments, or reports. Resolving a private ref still does not establish trustworthy publication or tag-movement age.

Inventory every `uses:` reference, including reusable workflows and Docker actions. Query official GitHub repository ref and release metadata, resolve each mutable version tag to its **current** underlying identity, and record actual release/artifact publication evidence. A commit date or the tag's original release date is not substitute age evidence. Missing proof of the current consumed identity's age blocks the upgrade.

Keep existing version tags per the accepted policy. Do not convert tags to SHA pins. Preserve existing immutable references unless intentionally upgrading their identity. Update callers/inputs/permissions only as required by the migration. Parse YAML with locked tooling and use installed actionlint if available. Missing native validation tools remain a reported gap. Do not dispatch workflows, expose secrets, or deploy to validate the upgrade. Socket Free does not cover these references.

## Container images

Inspect `opik/compose.yml` and all other owned image references. Resolve tags to the current registry identity and use trustworthy registry/publisher publication evidence for the actual image, plus native digest/integrity information. Image creation time and an original tag release date do not prove current artifact publication age. If no trustworthy timestamp exists, defer rather than pull an unverified candidate.

Retain mutable version tags as accepted by the user, recording underlying identities and the residual retargeting risk. Preserve existing digest pins unless upgrading their intended identity. After age verification, an authorized native `docker pull IMAGE` can check retrieval/integrity but is outside Socket Free. `docker compose -f opik/compose.yml config --quiet` checks syntax without starting services, provided it does not require loading real dotenv data into agent context. Missing tools or required credentials are gaps. Never run compose up or deploy as validation.

## Related

- [Maintain Dependencies](../SKILL.md)
- [Verification](verification.md)
- [Delivery](delivery.md)
- [Authoritative policy](../../../rules/dependency-security.md)
