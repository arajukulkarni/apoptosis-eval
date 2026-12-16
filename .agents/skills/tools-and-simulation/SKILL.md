---
name: tools-and-simulation
description: Authoring, simulating, debugging, and verifying agent tools and evaluation cases. Use when changing a global tool adapter, local agent tool, SimulationCatalog, evaluation case or suite YAML, or debugging a live session or tool-call trace.
---

Workflow and reference for building simulation-friendly tools, debugging live `dev-stack` sessions, and verifying tool-call behavior end-to-end.

## 1. Tool Ownership Boundary

Decide where a tool belongs before writing code:

- **Shared/upstream business tools (`agent-platform/src/tool_registry/infrastructure/global_tools/<tool_name>/adapter.py`):**
  Catalog, recipe, promotion, customer, order and basket upstream operations live in `tool_registry`. Every toolbox has `/toolboxes/<name>/direct/mcp` and `/toolboxes/<name>/indirect/mcp`; the latter exposes discovery, invocation and optional code mode. Domains supply simulation metadata separately through `agent_simulation`.
- **Local session/widget tools (`commerce-agent/src/commerce/infrastructure/agent_tools/`):**
  Only tools that mutate or render Commerce's own in-process `ConversationState` (`propose_basket_change`, `confirm_basket_change`, `show_products`, `show_recipe`, `suggest_replies`) live in `commerce-agent/src/commerce`.

---

## 2. Authoring a Global Tool and Its Domain Simulation

1. Define `GlobalInputModel` and `GlobalOutputModel` in the global adapter with typed Pydantic fields and descriptions. The adapter owns only the live contract and upstream execution.
2. Select the global name under `toolboxes.commerce.tools` in `agent-platform/src/tool_registry/config/common.yaml`, with an alias when needed. Global adapters are registered automatically. For an external MCP, publish it with `tool-registry publish URL --scope S --version N` and pin its canonical ID in YAML instead.
3. Run `just sync-toolboxes` against the local registry to update the committed commerce snapshot.
4. Declare domain simulation in strict domain YAML (`commerce-agent/src/commerce/infrastructure/simulation/simulation.yaml`). Define resources with `tool`, optional `pointer`, `identity`, optional `scope_header` from `request_headers`, and optional `admin_edit`. Under `tools`, grant capabilities (`read`, `seed`, `create`, `update`, `remove`) per simulation key (canonical tool ID or `local/<name>`). Supply simulation instructions as behavioral guidance (what the tool does, how totals or fields are computed), or point at a maintained program file under `programs/`. Tools without domain entries are simulatable with no resources and no domain instructions. Declare `search` (fields, synonyms, stopwords) on resources searched by free text; programs call `world.search_<r>` and never hand-code matching. Shape stored data with `generate` policies (`min_results`, `generate_missing`, `guidance`) in cases or Playground presets, not with instructions; keep `instructions` to behavior only.
5. Classify the canonical ID in `commerce-agent/src/commerce/model/tool_policy.py`:
   - `DEFAULT_PUBLIC_READ_ONLY_IDS`: callable by anonymous and logged-in customers.
   - `DEFAULT_AUTHENTICATED_READ_ONLY_IDS`: callable only when logged in.
   - `PROTECTED_CANONICAL_IDS`: private writes, invoked by `ToolboxAdapter` only after two-turn confirmation.
6. For a new read tool, add `commerce/<tool>: {}` to the shopping agent's frontmatter `tools` map and update the relevant domain workflow skill. Keep tool lists out of the prompt body and fetch Python type declarations through `get_tool(names=[...])` before code execution.

**Completion criterion:** The committed snapshot contains the new contract, the shopping declaration selects it explicitly, and two in-process worlds resolve and execute the tool's simulation program without sharing resource mutations.

## 3. Authoring or Updating a Local Session/Widget Tool (`commerce`)

Local tools in `commerce-agent/src/commerce/infrastructure/agent_tools/` subclass `ToolInput` and `ToolOutput` and register in `DEFINITIONS` (`commerce-agent/src/commerce/infrastructure/agent_tools/registry.py`):

Declare session/widget tools under their bare local names in the shopping agent's `tools` map. Host-owned preference tools remain per-turn additions from the notebook resolver. See `agent-platform/docs/use/reference/agent-declarations.md` for aliases and per-agent description overrides.

- **Once-per-turn finality of `suggest_replies`:** In `commerce-agent/src/commerce/application/chat/continue_chat.py`, once a batch containing `suggest_replies` succeeds, `dispatch()` exhausts the remaining per-turn `TurnBudget` so `_BudgetCapability` strips tools on the next model step and forces the model to emit its final text reply immediately.
- **Widget deduplication:** Widget tool handlers in `commerce-agent/src/commerce/infrastructure/agent_tools/` (`suggest_replies.py`, etc.) replace duplicate suggestion-chip widgets within the same turn, and `ContinueChat` deduplicates identical widgets across tool calls.
- **Open-object tool schemas:** OpenAI's default schema transformer injects `"properties": {}` into nested open objects (`{"type": "object", "additionalProperties": True}`), which forces OpenAI's grammar to emit `{}`. `_OpenObjectPreservingTransformer` in `agent-platform/src/agent_runtime/backends/pydantic_ai/provider.py` strips that empty `"properties": {}` on open objects—preserve `"additionalProperties": True` without `"properties"` on any open dictionary parameter.

---

## 4. Configuring in-process worlds and authoring simulation programs

Author simulation behavior using the **instructions → generated program → promote to file** workflow:

1. **Layer simulation behavior in YAML:** Read `commerce-agent/src/commerce/config/development.yaml` for Playground defaults and `commerce-agent/src/composition/development.py` for host construction. Configure `simulated_tools: all | none | [<simulation-key>...]`, initial `state`, and `instructions: {<simulation-key>: "..."}`. Defaults configure top-level `headers`, `state`, `simulated_tools`, `instructions`, `instruction_presets`, and `default_instruction_preset`.
2. **Construct the simulation host:** Build `SimulationHost(snapshots=..., simulation=..., local_contracts=...)`. Snapshots and local contracts supply schemas; the domain catalog owns resources, capabilities, and domain instructions. A world owns isolated state, selected simulation keys, layered instructions, and program files. Effective program precedence is **world program file > domain program file > generated program**. Generated programs receive domain instructions followed by world instructions. Passing world instructions for a tool resolved to a program file fails fast with `instructions for <key> are ignored by its program file`.
3. **Generate, inspect, and promote:** When no program file is declared, `SimulationHost.create_world` generates a typed Monty Python program (`import world; async def simulate(arguments: world.Input) -> world.Output: ...`) and caches it under `SIMULATION_PROGRAM_CACHE_DIR` (default `.cache/simulation-programs`). Inspect the generated program and its origins in the world session. When behavior is stable or requires deterministic logic beyond generation, save it as a maintained `.py` file beside domain YAML or evaluation cases and reference it via `programs: {<simulation-key>: ./path/to/program.py}`.
4. **Recover from program failures:** When a generated program fails at runtime or fails output schema validation, the simulator automatically attempts to repair it with error feedback and updates `ProgramCache` on success. Unrecovered failures (or failures in maintained file programs) raise `program_failed` (502) and record diagnostics with the program fingerprint and path; fix them by updating instructions or editing the maintained program file.

**Completion criterion:** Two independently created worlds execute the changed tool without sharing state, and effective program resolution follows world file > domain file > generated.

## 5. Debugging and exporting a Playground session

1. Follow `.agents/rules/local-services.md` before probing or starting services. For Commerce chat, use the owning customer's trusted Jumbo identity header trio. `DEV_MODE=1` selects developer projections including reasoning and tool frames; normal mode exposes customer projections.
2. Inspect `/chat/sessions/<session-id>` and `/chat/sessions/<session-id>/turns/<turn-id>` for ordered messages, tool traces, usage, and turn status. Inspect the same session's initial state and simulated resources in the embedded Playground at `/_dev/ui`. Worlds are in-process; use the host/application API for world inspection rather than assuming a registry simulation ID.
3. Use the Playground **Export YAML** panel actions **Conversation case YAML** or **First-decision case YAML**. These call `export_conversation_case` and `export_first_decision_case` and emit the common case schema. Conversation exports retain completed turns and initial world configuration; first-decision exports retain prior completed history and the final input with `stop: first-decision`, without a world. Review observed expectations and validate with `load_case`, then place the case beside the appropriate `suite.yaml`. Add conversation identity fixtures under subject-validated `setup` when needed; the first-decision subject rejects `setup` and world configuration.

**Completion criterion:** The destination suite loads the exported case and validates its subject capabilities. Conversation cases retain their isolated initial world configuration; first-decision cases retain prior history and the observed decision expectations. Neither depends on a browser session or Commerce HTTP host.

## 6. Verifying declarative evaluations

1. Put conversation cases in `commerce-agent/src/commerce/evaluation/conversations/`, first-decision cases in `commerce-agent/src/commerce/evaluation/first_decisions/`, and preference cases in `commerce-agent/src/commerce_preference_notebook/evaluation/cases/`. Each directory owns `suite.yaml`, selecting a subject factory and repetition/pass-rate policy. Use `Case`, `load_case`, `load_suite`, `render_case_yaml` and `run_suite` from `agent_evaluation`; optimization consumes the same suite.
2. Script deterministic conversations with `turns`. Add `user: {persona: ..., max_turns: ...}` for generated messages after scripted turns; with empty `turns`, the simulated user supplies the opener. `max_turns` includes scripted turns and must not be smaller than their count. Put tool trajectories under `expect.tool_calls` with `tool` and optional `args`, contiguous `any_order` groups, or `[]` for no business-tool calls. Use `expect.output` for supported structured subjects, `expect.criteria` for assertions, and `expect.metrics` for named Opik measures. Unknown case keys are errors; explicit `setup` is validated by the domain subject.
3. Run selected cases with `just evaluate commerce-agent/src/commerce/evaluation/conversations --case product-search-tomatoes`, or run `just evaluate commerce-agent/src/commerce/evaluation/first_decisions` and `just evaluate commerce-agent/src/commerce_preference_notebook/evaluation/cases`. Fully simulated conversation cases and snapshot-backed first decisions need no registry or HTTP commerce host; only non-simulated tools require registry passthrough. Follow the owning integration agent's verification schedule for `just lint`, `just test`, and persistence checks rather than running competing checks mid-change.
4. Configure models explicitly: subject options or `DEFAULT_MODEL`, `SIMULATED_USER_MODEL` for generated user messages, and suite `judge.model` or `JUDGE_MODEL` for criteria. One shared tool-less judge evaluates case criteria followed by suite criteria with reference-document contents and observed evidence. No Opik server or evaluation tracing is required by the suite runner. Inspect `<AGENT_EVALUATION_REPORT_DIR>/<suite>/<run-id>/report.json` and `report.md`; the default root is `artifacts/evaluations`. CLI exit codes are 0 accepted, 1 report-backed failure and 2 configuration error.
5. Budget roles are `target` and `evaluators`. Configured call/cost ceilings require accounted subject backend requests and reject simulated subjects, the first-decision probe, simulated users and model-backed Opik metrics. Unknown cost fails closed; the last observed call may exceed a cost ceiling. Preserve actual usage, partial evidence and errors rather than guessing a zero cost.
6. Optimize a first-decision suite with `just optimize-tools commerce-agent/src/commerce/evaluation/first_decisions search_products 1`. It runs the baseline and candidate trials and previews changes; apply only when explicitly requested. First-decision partial credit remains an optimization signal, but acceptance requires a complete tool/argument match.

**Completion criterion:** The owning verifier has exercised offline checks and the selected model-backed evaluation against the configured repetitions and minimum pass rate. Reports retain every trial's observed evidence and failure reason. Permanent guidance uses the common case schema and program simulation through instructions, generated programs, and maintained program files.


## Reference documentation

- `commerce-agent/docs/how-to/add-a-local-tool.md`
- `commerce-agent/docs/how-to/use-tool-registry-tools.md`
- `commerce-agent/docs/how-to/customize-simulation.md`
- `commerce-agent/docs/how-to/evaluate-agents.md`
- `agent-platform/docs/contribute/tutorials/add-a-global-tool.md`
- `agent-platform/docs/use/reference/global-tool-adapters.md`
- `agent-platform/docs/use/reference/agent-simulation.md`
- `agent-platform/docs/use/reference/agent-evaluation.md`
