# Documentation and Knowledge Artifacts

## Keep knowledge current in the same change

Every change (code, configuration, contract, route, setting, tool, workflow, command, file move or rename) updates every affected knowledge artifact in the same change, never in a follow-up:

- the documentation sites: `agent-platform/docs/` and `commerce-agent/docs/`;
- the root, project (`<project>/README.md`) and package (`<project>/src/<package>/README.md`) READMEs;
- `AGENTS.md` and the rules in `.agents/rules/*.md`;
- the skills in `.agents/skills/**`: their procedures, paths, commands and completion criteria;
- the glossaries (`GLOSSARY-MAP.md` and each context `GLOSSARY.md`) and the ADRs in `<project>/docs/adr/`, as governed by [`domain.md`](domain.md);
- agent prompts and skills in `commerce-agent/src/commerce/agents/**` when the behavior they describe changes.

Before finishing, search all of these locations (`rg`) for every path, symbol, command, environment variable, route and term you renamed, moved or removed, and fix each hit. Never leave references to deleted files, removed flags or superseded workflows. A change is not done until its documentation is.

`<project>` is `agent-platform` or `commerce-agent` throughout this rule.

## The documentation sites are the source of truth

- Two Zensical sites built with the [Diátaxis](https://diataxis.fr/) framework are the single source of truth for purpose, public contracts, invariants, configuration, extension points and workflows. `just docs-build` must pass in strict mode.
- **Platform site (`agent-platform/docs/`)** serves two audiences:
  - **Use the platform (`use/`)** is for domain teams. Everything the platform offers them is documented across tutorials, how-to guides, reference and explanation, with rationale and runnable examples. That covers every public Python API, CLI, HTTP and MCP contract, configuration file, environment variable and extension point. A new or changed capability is not done until its `use/` pages are.
  - **Contribute (`contribute/`)** is for platform maintainers: environment setup, maintenance workflows, internals, import boundaries, testing conventions and documentation conventions.
- **Commerce site (`commerce-agent/docs/`)** is contributor documentation organized by Diátaxis. It covers at least:
  - dev machine setup;
  - changing agent behavior;
  - authoring skills;
  - customer memory (the preference notebook);
  - every kind of evaluation;
  - using the tool registry;
  - local tools;
  - simulation instructions, generated programs and maintained program files;
  - streaming;
  - dev mode;
  - HTTP API contracts.
- **READMEs:**
  - The root `README.md` is a short monorepo index: layout, quick start and shared commands.
  - `<project>/README.md` introduces its project, its commands and its documentation.
  - Each package `README.md` is an entry pointer of at most 40 lines: purpose, entry points, links to its docs pages, and its test command.
- **Glossaries.** Root `GLOSSARY-MAP.md` points to each context glossary: platform vocabulary in `agent-platform/GLOSSARY.md`, mirrored in `agent-platform/docs/use/reference/glossary.md`, and commerce vocabulary in `commerce-agent/GLOSSARY.md`, mirrored in `commerce-agent/docs/reference/glossary.md`. A glossary defines only canonical domain vocabulary: 1–2 sentence definitions of what a concept is, plus `_Avoid_` synonyms. It never holds implementation details, routes or status codes.
- **ADRs** live in `<project>/docs/adr/`.
- **Temporary artifacts.** Investigation notes, specs and tickets belong in `.scratch/`. Encode their lasting outcomes into the sites, READMEs, glossaries or ADRs, then delete them.

## Writing pages

- **Diátaxis quadrants:**
  - **Tutorials:** prerequisites, then numbered steps that each end with an observable result, then a "What you learned" list.
  - **How-to guides:** goal, prerequisites, steps, a "Verify" section, and a troubleshooting table wherever the code defines error codes for the task.
  - **Reference:** exhaustive tables taken from code (names, types, defaults, errors) with no narrative.
  - **Explanation:** problem, decision, rationale, trade-offs and limits.
- **Page frame.** Every page opens with its audience and outcome, and ends with `## Related` linking 2–4 pages of the same site. Every page appears in its site's `zensical.toml` nav.
- **Punctuation.** Do not use em dashes in documentation. Use commas, colons, parentheses, or separate sentences as appropriate. Use `N/A` rather than a dash as a table placeholder.
- **Platform `use/` pages stay domain-neutral.** Commerce paths and commands appear only inside `!!! example "Reference application (commerce-agent)"` admonitions.
- **Cross-site references.** Never write a Markdown link to a file outside the page's own `docs/`. Refer to the other site with a code span, such as `` `agent-platform/docs/use/reference/chat-turn-protocol.md` ``.
- **Code-block languages and file creation.** `python`, `sh`, `bash` and `http` mark runnable blocks only. Use `text` for signatures and shapes. Use `yaml` for YAML files and agent/skill Markdown declarations with YAML frontmatter so Zensical renders YAML syntax highlighting. YAML and JSON file examples must be complete, valid files. In tutorials and guides, instruct the reader to create each file directly with its contents shown in a dedicated code block (for example `Create /path/to/file.yaml:` followed by a `yaml` block); never wrap file contents inside Python `Path(...).write_text(...)` or shell `cat <<'EOF'` heredocs.
- **Example instructions.** Introduce explanatory snippets with simple wording such as "For example." When the reader must create, save, or replace a file, state that action and its path explicitly. Do not add repeated warnings that explanatory snippets are not files to create.
- **Examples are executed before publishing.** Use the procedure in `agent-platform/docs/contribute/how-to/write-platform-docs.md`; it applies to both sites. Do not add a permanent doc-test harness.
- **Temporary rule: do not document `agent_runtime.settings.load_settings` (remove this rule once `load_settings` is removed from `agent_runtime`):** `load_settings` should not be part of `agent_runtime`. Until it is removed from `agent_runtime`, never document or call `load_settings` in documentation examples; construct `RuntimeSettings(...)` directly with hardcoded values and `os.environ` for API keys/tokens so examples stay directly runnable. Remove this temporary rule once `load_settings` is removed from `agent_runtime`.

## Document current state, not historical evolution

Describe only current, factual architecture and behavior, never how the code evolved (for example "extracted from…", "formerly in…" or "moved out of…"). ADRs are the place to record why a non-obvious, hard-to-reverse trade-off was chosen.

## Reference stable, user-facing names

Reference public concepts, APIs, CLI commands, HTTP contracts and important user-authored or configuration files, for example:

- `commerce-agent/src/commerce/agents/*.md` and `commerce-agent/src/commerce/agents/skills/*.md`;
- `commerce-agent/src/commerce/evaluation/conversations/`, `commerce-agent/src/commerce/evaluation/first_decisions/`, and `commerce-agent/src/commerce_preference_notebook/evaluation/cases/`, each with `suite.yaml`;
- `commerce-agent/src/commerce/config/development.yaml`;
- `agent-platform/src/tool_registry/config/`;
- `.env.example` and `justfile`.

Do not document private helpers, internal module filenames or pinned dependency versions outside reference pages generated from the code.

## Evaluation documentation contract

- Document one strict case format (`turns`, optional `history`, `user`, `stop`, `world`, explicit domain `setup`, and `expect`) and `suite.yaml` with a subject factory. Use `agent-evaluation run SUITE_DIR [--case ID...]` or `just evaluate suite *args`; optimization consumes the same suite through `optimizer tool-calls --suite DIR`.
- Use `load_case`, `load_suite`, and `run_suite` for examples and loader round trips. Playground exports are **Conversation case YAML** and **First-decision case YAML**, produced by `export_conversation_case` and `export_first_decision_case`.
- Describe shared criteria judging through the tool-less runtime backend and budget roles `target` and `evaluators`. Configured budgets reject unaccounted subjects, simulated users, and model-backed Opik metrics.
- Document simulation through domain YAML and case `world: {state, simulated_tools, instructions, programs}`. Teach instructions, generated program, then promotion to a maintained file. Resource schemas and capabilities belong to the domain catalog; worlds select simulation keys and layer instructions or program files. Selection belongs to worlds, not agent frontmatter.
