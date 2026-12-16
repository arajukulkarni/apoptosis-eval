# Architecture and Style Guide

## Architecture and dependency direction

- Use a ports and adapters (hexagonal) architecture.
- Keep dependency direction moving strictly inward:
  `composition` → `infrastructure` → `application` → `model`.
- `model` depends on nothing outside the standard library.
- `application` depends only on `model` (and domain-neutral runtime contracts where applicable).
- `infrastructure` implements `application` ports and adapts external systems (HTTP, databases, MCP, LLMs, CLI).
- `composition` is the outer wiring layer that assembles concrete infrastructure adapters, configuration, and application use cases into runnable entry points.

## Ownership and long-term purpose

The repository is a temporary shared workspace for shaping platform capabilities while building a real commerce use case. Co-location must not dictate ownership, dependencies or deployment boundaries.

- The **commerce domain team** owns `commerce` and `commerce_preference_notebook`. Their applications, business rules, prompts, evaluation cases and domain adapters should be easy for that team to understand, modify and hand over without platform internals.
- The **platform team** owns reusable libraries and frameworks including `agent_runtime`, `agent_evaluation`, `optimizer` and `playground`. They are intended to move out of this repository and serve many teams. Their public APIs, configuration and documentation must be domain-neutral, independently consumable and designed to substantially reduce integration work and cognitive load for domain teams.
- The platform team owns `tool_registry` as a separately deployed federated registry and `agent_simulation` as an in-process library used by many teams. The registry owns global tools, scoped/versioned MCP publications and pinned toolbox selections. `agent_runtime` owns snapshot contracts, invocation, discovery and code mode. Simulation hosts consume snapshots and strict domain simulation YAML directly, without importing registry implementation. Domains own resource capabilities and simulation instructions; the platform resolves and executes per-tool simulation programs. Worlds select simulation keys independently of agent declarations. Neither capability requires a particular domain package or monorepo checkout.
- `agent_evaluation` owns one case format and suite runner for conversations, structured requests and first decisions, with subjects, expectations, simulated users, acceptance policy, budgets and reports. Domains supply subject factories and strict `setup` validation. `agent_simulation` owns world/environment/tool simulation infrastructure. `optimizer` consumes `load_suite` and `run_suite`; evaluation never depends on optimization algorithms.
- Company-wide standards such as the `jmb-*` identity headers may be used by platform components. `tool_registry` is intentionally the company tool layer and bundles Jumbo tool adapters and their toolbox configuration; that curated catalog is platform-owned by design. Distinguish shared company standards and supported catalog tools from assumptions about a particular domain application's implementation, deployment or package layout.
- A monorepo can temporarily share packaging and tooling for iteration, but do not introduce dependencies on project paths, hidden dynamic imports or deployment assumptions that would hinder independent extraction or multi-team use. Prefer explicit configuration, neutral contracts and injected integrations. Do not confuse examples of domain usage with platform defaults.
- Platform documentation is part of the product: each package/service must provide actionable onboarding, public API or HTTP contracts, configuration, extension points, examples, operation, troubleshooting and limitations sufficient for another team to use it without reading internals. Keep examples neutral or clearly identified as external domain examples.
- Existing violations of these ownership boundaries are migration work, not reasons to introduce further application coupling. Record them as tickets/specs in `.scratch/` and fix them within approved scope; do not add compatibility layers or quietly expand unrelated work.

## Package boundaries

Split code across `commerce-agent/src/` (the `wout-commerce-agent` domain wheel) and `agent-platform/src/` (the `jumbo-agent-platform` platform wheel) into three kinds of top-level packages:

1. **Domain packages**: own business rules, domain vocabulary, prompts/declarations, evaluation cases and domain-specific adapters.
2. **Generic packages**: reusable, domain-agnostic libraries and services (such as agent runtimes, tool registries/simulators, evaluation suite runners or optimizers).
3. **Composition root (`composition`)** — wires domain packages to generic packages and owns process entry points.

Rules for package isolation:

- Generic packages must never import domain packages or `composition`, directly or lazily, in production code or tests.
- Domain production code must never import `composition`.
- Generic packages must not assume a particular domain application's internal vocabulary, implementation or package layout. Take domain inputs via configuration, declarations, schemas or injected ports. Company-wide `jmb-*` identity headers are a shared standard and may be used across platform components.
- `tool_registry` intentionally bundles the company's Jumbo upstream tool adapters, their toolbox configuration and associated tests. This curated company tool catalog and standard identity headers are platform-owned by design. Keep registry core and extension contracts usable by many teams without depending on the commerce application or its internal models.
- Tests for generic behavior live in the generic package using neutral fixtures. Tests that exercise domain workflows across packages live in the domain package or `composition`.
- Every package directory has a short `README.md` entry pointer, and its contracts are documented on its project's documentation site; both are updated in the same change as the code (see [`documentation.md`](documentation.md)).

## Directory structure conventions

Organize packages by architectural role and responsibility rather than creating placeholder directories to match a template. Add a directory or interface only when there is an actual responsibility and consumer; remove directories that become empty pass-throughs.

- **Hexagonal services (`commerce` and `tool_registry`):** Stateful services that own their respective domain or platform invariants and talk to multiple external transports (HTTP, MCP, MongoDB, LLMs) use Hexagonal Architecture (`model/`, `application/`, `infrastructure/`, `config/`).
- **Capability-grouped libraries and CLIs (`agent_runtime`, `agent_evaluation`, `agent_simulation`, `playground`, `optimizer`):** Technical libraries, developer UIs, and CLIs are organized directly into capability modules or subpackages rather than artificial `model/application/infrastructure` pass-through layers, following [CUPID](https://cupid.dev/) properties (Composable, Unix philosophy, Predictable, Idiomatic, Domain-based).
- **Deep modules and Balanced Coupling (`codebase-design` & `balanced-coupling`):**
  - **No horizontal grab-bags (Low Strength + Low Distance = Low Cohesion):** Never cram unrelated domain concepts, ports, stores, or callbacks into a single catch-all file (`models.py`, `ports.py`, `contracts.py`, `callbacks.py`, `helpers.py`, `utils.py`, `mongo_stores.py`). Organize modules by cohesive domain concept or capability (`basket.py`, `conversation.py`, `preferences.py`) so each module changes for one reason.
  - **Preserve locality (High Strength + Low Distance = High Cohesion):** Keep code that shares tight internal knowledge and co-evolves inside the same deep module behind a small public interface. Do not fragment one cohesive concept across tiny pass-through files or force a `usecases/` + `ports/` subdirectory split when a flat feature module is clearer.
  - **Apply the deletion test and seam discipline:** If deleting a module or wrapper removes complexity rather than pushing it to callers, inline it. Introduce a port/seam only where $\ge 2$ adapters exist (e.g., production + in-memory test stand-in) or at a true external boundary—never 1-to-1 single-adapter indirection.
```text
commerce-agent/src/ (and agent-platform/src/)
├── <hexagonal_service>/
│   ├── model/                 pure domain entities, value objects, and policies (stdlib only)
│   ├── application/           use cases and outbound ports at real external seams, grouped by feature
│   ├── infrastructure/        concrete adapters grouped by role (e.g., persistence/, http_api/)
│   └── config/                environment-backed settings and config validation
├── <capability_library>/      deep capability modules/subpackages with small public interfaces
└── composition/               wiring and process entry points
```

## Layer responsibilities

### Model (`model/`)

- Contains entities, value objects, domain rules, and deterministic policies.
- Keep model code technology-agnostic: no repositories, HTTP, database clients, framework types, CLI concerns, or wire serialization methods.
- Prefer placing logic in `model/` when it expresses domain meaning rather than application orchestration or infrastructure wiring.

### Application (`application/`)

- Contains use cases, orchestration, permission checks, and outbound port definitions (repositories, gateways, publishers, transaction boundaries).
- Group by business feature when a package has multiple distinct features; keep a feature's use case and its outbound ports together when they co-evolve, and collapse thin or pass-through wrappers rather than maintaining 1:1 indirection around upstream endpoints or stores.
- Keep feature-specific collaborators inside the feature module/package. Use `application/shared/` only for types genuinely consumed by multiple features.
- Type dependencies with explicit ports or runtime protocols rather than `Any`.
- Do not put route handlers, database queries, framework setup, request parsing, or environment reads in `application/`.

### Infrastructure (`infrastructure/`)

- Contains concrete implementations of application ports: database stores, HTTP/MCP clients and servers, framework backends, and transport mappers.
- Name subdirectories after their adapter role (such as `persistence/`, `http_api/`) rather than generic technology buckets.
- Keep small, explicit translation points at boundaries so external wire shapes and framework details do not leak into `application/` or `model/`.
- Migrate internal callers directly when refactoring; do not retain obsolete compatibility shims or re-export modules.

### Config (`config/`)

- Contains environment reading, configuration parsing, and validation.
- Pass configuration inward as an explicit input constructed at startup or composition time; do not read environment variables deep inside use cases or model code.

## Dependencies and overrides

- When a function or class needs injectable seams, pass collaborators explicitly (or via a small typed `Dependencies` container) rather than using module-level globals.
- Use dependency injection to make real external boundaries explicit and testable, not to add an interface per function.

## Tests

- Colocate test files as `<module>_test.py` (or `<module>.test.<ext>` for JS/TS) next to the module whose public seam they test.
- **The interface is the test surface (`tdd` & `codebase-design`):** Test behavior through pre-agreed public seams, never private helpers, internal collaborators, or tautological assertions.
- **Replace, don't layer:** When deepening a cluster of shallow modules into one deep module, replace old internal unit tests with behavioral tests at the deepened module's interface and delete the obsolete shallow tests.

## Linting and formatting

- Use the project's standard lint, format, and test commands before introducing ad-hoc scripts.
- Prefer automatic fixers over manual formatting cleanup.
- After making changes, run the linter/formatter and relevant tests, then resolve any issues.
