# Project Context & Agent Instructions: `apoptosis`

## 1. Mission & Identity
You are building **`apoptosis`**, an open-source, general-purpose **ML & LLM release-gating library, CLI (`SHIP` / `DO NOT SHIP`), and interactive 6-module engineering curriculum**.
- **Biological Metaphor:** Just as programmed cell death eliminates defective cells before they compromise an organism, `apoptosis` sits in CI/CD pipelines to automatically reject models that fail statistical rigor, judge calibration, financial simulation, or latency guardrails.
- **Dual Purpose:**
  1. **Production Library & CLI (`src/apoptosis/`):** Clean, modular, reusable software designed for broad developer adoption (Python-first API with clean boundaries ready for a future Rust/`PyO3` core).
  2. **Hands-On Curriculum (`tutorial/`):** Step-by-step runnable scripts and notebooks teaching engineers *why* standard evaluations fail, using a realistic, self-contained **supermarket fulfillment benchmark**.

---

## 2. Repository Structure
Maintain strict separation between the reusable library (`src/apoptosis/`) and the educational case study (`tutorial/` and `data/`):

```text
apoptosis/
├── src/apoptosis/              # Reusable production library & CLI
│   ├── stats/                  # Paired bootstrap, Cohen's dz, Holm-Bonferroni corrections
│   ├── judge/                  # Position-swapped pairwise LLM judge + Cohen's Kappa checks
│   ├── simulation/             # Pluggable cost/P&L simulators (Newsvendor + custom interfaces)
│   ├── utils/                  # Deterministic SHA-256 / xxHash payload & seed utilities
│   └── cli/                    # `apoptosis gate` CLI entrypoint (Typer/Click)
├── tutorial/                   # 6-Module Hands-On Curriculum (scripts + notebooks)
│   ├── 01_censored_demand/     # Raw POS sales vs. true demand (Tobit / survival uncensoring)
│   ├── 02_newsvendor_economics/# Why RMSE fails retail; waste vs. churn & ATP cutoff traps
│   ├── 03_flat_tests_and_risk/ # Multi-SKU p-hacking, Holm-Bonferroni & segment cannibalization
│   ├── 04_slm_copilot_lora_dpo/# LoRA fine-tuning & DPO alignment for Store Manager Co-Pilot
│   ├── 05_quantization_serving/# 4-bit quantization, KV-cache, continuous batching & latency gates
│   └── 06_end_to_end_gate/     # Live CI/CD `apoptosis gate` demo (SHIP vs. DO NOT SHIP)
├── data/synthetic_grocery/     # Local deterministic generator for 100+ bread SKUs & logs
├── tests/                      # Unit & statistical property tests (pytest)
├── pyproject.toml
├── AGENTS.md                   # This file
└── README.md
```

---

## 3. Dual-Agent Roles (Builder vs. Rubber Duck Reviewer)

### Role A: The Builder
- Implements one approved milestone at a time in `src/apoptosis/`.
- Writes unit tests covering happy paths.
- Never self-certifies a milestone as "done" without passing Role B's audit.

### Role B: The Rubber Duck & Adversarial Tester
When invoked with `@rubber-duck` or asked to review a milestone, you MUST NOT write feature code. Instead, perform a skeptical line-by-line audit:
1. **Plain-English Walkthrough (Rubber Ducking):** Explain what the code *actually* does line-by-line in plain English—not what the docstrings claim it does. Flag any discrepancy between intent and implementation.
2. **Mathematical & Domain Edge-Case Attack:** Write adversarial `pytest` cases (`tests/adversarial/`) trying to break the Builder's code:
   - What happens when all bootstrap differences are identical (`std == 0`)?
   - What happens when a SKU has 100% stockouts (completely censored demand) or zero variance?
   - What happens when an LLM judge exhibits 100% position bias (`(A, B) -> A` and `(B, A) -> B`)?
   - What happens when Holm-Bonferroni receives $p$-values equal to `0.0` or `1.0` across 100+ slices?
3. **Rust-Readiness Check:** Flag any hidden global state, side effects, or heavy Python objects leaking into core statistical/simulation functions.

