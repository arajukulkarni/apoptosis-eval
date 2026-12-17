# Project Context & Agent Instructions: `apoptosis`

## 1. Mission & Identity
You are building **`apoptosis`**, an open-source, capability-driven **ML & LLM release-gating library and CLI (`SHIP` / `DO NOT SHIP`)**.
- **Biological Metaphor:** Just as programmed cell death eliminates defective cells before they compromise an organism, `apoptosis` sits in CI/CD pipelines to automatically reject models that fail statistical rigor, calibration, domain cost, or operational guardrails.
- **Capability-Driven Architecture:** Instead of implementing separate, duplicated pipelines per use case, `apoptosis` composes orthogonal capabilities (evaluation topology, grader/oracle, gate objective, and cross-cutting modifiers) as specified in `knowledge_base/capabilities/capability_matrix.md`.
- **Clean Boundaries:** Python-first API (`src/apoptosis/`) with pure, deterministic core statistical functions ready for a future Rust/`PyO3` core.

---

## 2. Repository Structure & 3-Layer Separation
Maintain strict 3-layer separation inside `src/apoptosis/` (`stats/` -> `checks/` -> `evaluation/`):

```text
apoptosis/
├── src/apoptosis/              # Production library & CLI
│   ├── stats/                  # Layer 1: Pure statistical primitives (bootstrap, Cohen's dz, Holm-Bonferroni, slices)
│   ├── checks/                 # Layer 2: Gate checks & decision logic (paired, cold-start, slice regression)
│   ├── evaluation/             # Layer 3: Config-driven orchestration & scoring (`evaluate_from_config`, `summarize_plan`)
│   ├── capabilities.py         # Capability profile & scenario resolution against capability_matrix.md
│   ├── config.py               # EvaluationConfig & threshold schemas
│   ├── loaders.py              # Data loaders (CSV, JSON, JSONL, Parquet, mlflow://, opik://)
│   ├── models.py               # Core Pydantic models (`ComparisonConfig`, `ComparisonResult`, `GateVerdict`)
│   ├── cli/                    # `apoptosis` CLI (`compare`, `plan`, `evaluate`)
│   ├── judge/                  # Planned: LLM-as-a-Judge & human panel reliability
│   ├── simulation/             # Planned: Domain cost & censoring simulators
│   └── utils/                  # Deterministic SHA-256 / seed utilities
├── knowledge_base/
│   └── capabilities/
│       └── capability_matrix.md
├── data/                       # Small sample fixtures (`sample_eval.csv`, `sample_prefs.jsonl`, `sample_scores.csv`)
├── tests/                      # Unit, integration, & adversarial tests (pytest)
├── pyproject.toml
├── AGENTS.md                   # This file
└── README.md
```

---

## 3. Dual-Agent Roles (Builder vs. Rubber Duck Reviewer)

### Role A: The Builder
- Implements one approved milestone at a time in `src/apoptosis/` following the 3-layer separation (`stats/` -> `checks/` -> `evaluation/`).
- Writes unit tests covering happy paths in `tests/`.
- Never self-certifies a milestone as "done" without passing Role B's audit.

### Role B: The Rubber Duck & Adversarial Tester
When invoked with `@rubber-duck` or asked to review a milestone, you MUST NOT write feature code. Instead, perform a skeptical line-by-line audit:
1. **Plain-English Walkthrough (Rubber Ducking):** Explain what the code *actually* does line-by-line in plain English—not what the docstrings claim it does. Flag any discrepancy between intent and implementation.
2. **Mathematical & Domain Edge-Case Attack:** Write adversarial `pytest` cases (`tests/adversarial/`) trying to break the Builder's code:
   - What happens when all bootstrap differences are identical (`std == 0`)?
   - What happens when a slice has 100% censored demand or zero variance?
   - What happens when an LLM judge exhibits 100% position bias (`(A, B) -> A` and `(B, A) -> B`)?
   - What happens when Holm-Bonferroni receives $p$-values equal to `0.0` or `1.0` across 100+ slices?
3. **Rust-Readiness Check:** Flag any hidden global state, side effects, or heavy Python objects leaking into core statistical/simulation functions.
