---
name: prompts-and-skills
description: Step-by-step workflow for creating, wiring, debugging, and evaluating agent prompts and on-demand skills. Use when modifying commerce-agent/src/commerce/agents/*.md, adding or updating skills in commerce-agent/src/commerce/agents/skills/*.md, refreshing optimizer-invariants, or debugging skill loading in sessions.
---

Operational workflow for authoring, wiring, debugging, and verifying agent prompts and on-demand skills. Follow the architectural constraints in [`.agents/rules/prompts-and-skills.md`](../../rules/prompts-and-skills.md).

## 1. Authoring or Updating a Skill (`commerce-agent/src/commerce/agents/skills/<skill-id>.md`)

1. **Create or edit `commerce-agent/src/commerce/agents/skills/<skill-id>.md`** with exact `id` and `description` frontmatter:
   ```markdown
   ---
   id: <skill-id>
   description: <Concise Dutch trigger description shown in the deferred capability catalog>
   ---
   # <Title>

   ## 1. Kies de minimale stappen en haal types op met één `get_tool(names=[...])`
   - Map each user intent within this domain to the minimum required toolbox read tools.
   - Instruct the agent to call `get_tool(names=[...])` once for any tool whose `type_declaration` is not yet in the conversation.

   ## 2. Reken- en workflowprincipes
   - State domain-specific calculation, aggregation, fallback, and basket-proposal rules.

   ## 3. Composable Monty-Python patroon (`execute_code`)
   - Provide an adaptable `async def main(tools):` building block (`await asyncio.gather(...)`, `for`-loop deduplication/aggregation, stage-2 chaining in the same script, compact dict projection).
   ```
2. **Wire the skill into the agent declaration (`commerce-agent/src/commerce/agents/shopping-agent.md`):**
   - Add `<skill-id>` under `skills:` in YAML frontmatter.
   - Add a 1-line routing bullet under `Laad eerst de passende skill (load_capability)` in the prompt body.
   - Update `commerce-agent/src/commerce/agents/declarations_test.py` if the expected skill list changed.

---

## 2. Updating the Base Agent Prompt

When you edit the prompt body of `commerce-agent/src/commerce/agents/shopping-agent.md`, leave `optimizer-invariants` omitted. The optimizer automatically infers invariants from the prompt body when optimizing; declaring them in frontmatter is only needed to override inference with hand-crafted constraints or disable checks with `optimizer-invariants: []`. Never run `extract-invariants --apply` as a post-edit routine.

1. **Preview what the optimizer will infer (optional, read-only):**
   ```sh
   uv run optimizer extract-invariants --agent commerce-agent/src/commerce/agents/shopping-agent.md
   ```
2. **Verify declaration and unit tests:**
   ```sh
   uv run pytest agent-platform/src/agent_runtime commerce-agent/src/commerce/agents agent-platform/src/optimizer
   ```
**Completion criterion:** `just test` passes and the pages listed under Reference documentation reflect the change, per `.agents/rules/documentation.md`.

---

## 3. Debugging Skill Loading & Code Mode in Live Sessions

1. **Inspect a live `dev-stack` session (`GET /chat/sessions/<app-session-id>` or Playground UI at `http://127.0.0.1:8001/_dev/ui`):**
   ```sh
   curl -s http://127.0.0.1:8001/chat/sessions/<app-session-id> \
     -H 'jmb-authenticated: true' \
     -H 'jmb-customer-id: cust-dev-001' \
     -H 'jmb-customer-type: B2C' | jq '{usage, messages, simulation_reference, headers, tool_trace, turns}'
   ```
   - Pass the owning customer's trusted Jumbo identity header trio (`jmb-authenticated: true`, `jmb-customer-id`, `jmb-customer-type`); no separate developer diagnostics token is required in development mode (`DEV_MODE=1`). Use `GET /chat/sessions/<app-session-id>/turns/<turn-id>` to inspect a single turn directly.
   - `tool_trace` records `load_capability` at the start of the turn (`{"sequence": 1, "name": "load_capability", "arguments": {"id": "<skill-id>"}, "response": {"instructions": "..."}}`), followed by `get_tool(names=[...])` and `execute_code`. `turns` includes per-turn `diagnostics` and `timing`.
   - In the embedded Gradio Playground chat view (`http://127.0.0.1:8001/_dev/ui`), loaded skills appear as collapsible `📚 #1 load_capability → <skill-id> (ok)` cards.
   - Once loaded in a session, the skill ID is stored in `ConversationState.loaded_skills` and replayed in `message_history` on subsequent turns without re-calling `load_capability`.
2. **Evaluate conversation behavior and first decisions through the owning suites:**
   ```sh
   just evaluate commerce-agent/src/commerce/evaluation/conversations --case product-search-tomatoes
   just evaluate commerce-agent/src/commerce/evaluation/first_decisions
   ```
   Both use the common case schema and `suite.yaml`. Use scripted `turns` for deterministic messages, `user` only for generated messages, explicit subject-validated `setup`, and `expect` for assertions. Add a focused case when the changed behavior lacks coverage. Conversation cases exercise skill loading and full responses; first-decision cases stop before business-tool execution and cannot prove skill loading or state mutations. Keep case world configuration aligned with the simulation program workflow (`state`, `simulated_tools`, `instructions`, `programs`) when cases simulate tool behavior.
3. **Inspect acceptance and evidence:** Read `report.md` (failed trials with reasons) and then a trial's `report.md` beneath `<AGENT_EVALUATION_REPORT_DIR>/<suite>/<run-id>/` (default root `artifacts/evaluations`); the complete redacted evidence is in the trial's `evidence.json`, to open only when needed. Each case must meet the suite's minimum trial pass rate. CLI exit codes are 0 accepted, 1 report-backed failure and 2 configuration error. Missing required model configuration fails before trial work; model-backed judging still costs money without an Opik server. Keep prompts and case expectations honest rather than weakening checks to pass.
4. **For optimization, use the same first-decision suite:** `optimizer tool-calls --suite DIR --target prompt` or `--target both`, or `just optimize-tools commerce-agent/src/commerce/evaluation/first_decisions search_products 1 prompt`. Review baseline, trials and preview diff before applying a result. Numeric first-decision partial credit does not imply a passing expectation. Budget ceilings are unsupported for the unaccounted first-decision probe and simulated conversation subjects.

---

## Reference documentation

- `commerce-agent/docs/how-to/change-agent-behavior.md`
- `commerce-agent/docs/how-to/author-skills.md`
- `commerce-agent/docs/tutorials/change-the-shopping-agent.md`
- `commerce-agent/docs/how-to/evaluate-agents.md`
- `commerce-agent/docs/how-to/debug-a-turn.md`
- `agent-platform/docs/use/reference/agent-declarations.md`
- `agent-platform/docs/use/tutorials/optimize-prompts-and-tools.md`
