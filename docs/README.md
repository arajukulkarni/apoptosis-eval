# `apoptosis` Documentation

`apoptosis` is a statistical release-gating engine that turns Champion vs. Challenger (and 1-model cold-start) evaluation data into deterministic **SHIP** or **DO NOT SHIP** verdicts.

## Architecture (3-Layer Separation)

1. **`apoptosis.stats`** — Pure statistical primitives (no gate verdicts or I/O):
   - Paired differences, standard error, Cohen's $d_z$ (`descriptive.py`)
   - Percentile bootstrap confidence intervals & null-shifted bootstrap $p$-values (`bootstrap.py`)
   - Holm-Bonferroni family-wise error rate correction (`multiple_testing.py`)
2. **`apoptosis.checks`** — Modular release-gate tests that compose `stats` primitives into `GateVerdict` decisions:
   - Superiority & cold-start verdicts (`decision.py`, `paired.py`)
   - Multi-slice regression checks with Holm-Bonferroni (`slices.py`)
   - Multi-dimensional non-inferiority safeguard checks (`non_inferiority.py`)
3. **`apoptosis.evaluation` & `apoptosis.cli`** — Config-driven orchestrator (`runner.py`, `scoring.py`) and CLI (`apoptosis compare`, `apoptosis plan`, `apoptosis evaluate`). Both `compare` and `evaluate` support `--short` (key results only) and `--long` (default full output) for plain-text and `--json` output.

## Implemented Scenarios

See [scenarios_implemented.md](scenarios_implemented.md) for full mathematical definitions, YAML configurations, sample datasets, and CLI commands for all currently implemented scenarios:

| Scenario | Name | Status |
|---:|---|---|
| **1** | Single Human + Champion + Challenger (`2-model-paired`) | Implemented |
| **3** | Single Human + 1 Model Cold Start (`1-model`) | Implemented |
| **14** | Deterministic Rules / Assertions + 1 or 2 Models | Implemented (Partial: exact-match & numeric rule scoring) |
| **15** | Multi-Dimensional / Non-Inferiority Safeguards ($-\Delta$) | Implemented |
| **16** | Multi-Slice / Subgroup Evaluation (Holm-Bonferroni) | Implemented |

For the full 20-scenario capability matrix, see [capability_matrix.md](../knowledge_base/capabilities/capability_matrix.md), and for quick verification commands, see [commands.md](../commands.md).
