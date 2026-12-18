# `apoptosis` Documentation

`apoptosis` is a statistical release-gating engine that turns Champion vs. Challenger (and 1-model cold-start) evaluation data into deterministic **SHIP**, **DO NOT SHIP**, or **INCONCLUSIVE** verdicts.

## Architecture (3-Layer Separation)

1. **`apoptosis.stats`** — Pure statistical primitives (no gate verdicts or I/O):
   - Paired differences, standard error, Cohen's $d_z$ (`descriptive.py`)
   - Percentile bootstrap confidence intervals & null-shifted bootstrap $p$-values (`bootstrap.py`)
   - Holm-Bonferroni family-wise error rate correction (`multiple_testing.py`)
   - Inter-rater agreement: Cohen's $\kappa$, Fleiss' $\kappa$, Krippendorff's $\alpha$, outlier detection & consensus (`agreement.py`)
   - Unpaired two-sample bootstrap CI & permutation $p$-values (`unpaired.py`)
   - Statistical power, Minimum Detectable Effect (MDE), and sample-size planning (`power.py`)
2. **`apoptosis.checks`** — Modular release-gate tests that compose `stats` primitives into `GateVerdict` decisions (`SHIP`, `DO NOT SHIP`, `INCONCLUSIVE`):
   - Superiority & cold-start verdicts (`decision.py`, `paired.py`)
   - Multi-human panel reliability & consensus gating (`human_panel.py`)
   - Unpaired shadow-traffic comparisons (`unpaired.py`)
   - Multi-slice regression & non-inferiority checks with Holm-Bonferroni, per-slice MDE, and `small_slice_policy` (`inconclusive`, `merge_other`, `warn_skip`) (`slices.py`)
   - Multi-dimensional non-inferiority safeguard checks with `INCONCLUSIVE` when underpowered (`non_inferiority.py`)
3. **`apoptosis.evaluation` & `apoptosis.cli`** — Config-driven orchestrator (`runner.py`, `scoring.py`) and CLI (`apoptosis compare`, `apoptosis plan` including `apoptosis plan --power`, `apoptosis evaluate`). Exit codes: `0` (`SHIP`), `1` (`DO NOT SHIP`), `2` (usage/config error), `3` (`INCONCLUSIVE`). Reports include `mde` and `min_n` fragility warnings (`n < min_n`). Both `compare` and `evaluate` support `--short` (key results only) and `--long` (default full output) for plain-text and `--json` output, as well as `--explain` (backed by `src/apoptosis/result_explainer/`), which appends a plain-English LLM explanation and prints the actual model used (`Explanation (<model>):` in text output, `"explanation_model"` in `--json` output).

## What `Topology` Means

In `src/apoptosis/capabilities.py`, `Topology` describes how models and annotations are structured in your evaluation dataset:

- **`1-model` (`SINGLE_MODEL`)**: Only one model (`has_champion` or `has_challenger`, not both) is present. Used for cold-start / quality-floor evaluation against `hyperparameters.target_floor` (e.g., Scenario 3).
- **`2-model-paired` (`TWO_MODEL_PAIRED`)**: Both `has_champion` and `has_challenger` are present, `paired_items` is `true` (both models evaluated on the exact same items), and at least one grader/annotation exists. Used for paired Champion vs. Challenger tests (e.g., Scenario 1).
- **`2-model-unpaired` (`TWO_MODEL_UNPAIRED`)**: Both `has_champion` and `has_challenger` are present with at least one grader, but `paired_items` is `false` (models are evaluated on separate item sets; implemented Scenario 19).
- **`label-free-drift` (`LABEL_FREE_DRIFT`)**: Both `has_champion` and `has_challenger` are present, but no graders or annotations are available (`GraderType.NONE`). Routes to distribution-drift checks (planned Scenario 20).

## Implemented Scenarios

See [scenarios_implemented.md](scenarios_implemented.md) for full mathematical definitions, YAML configurations, sample datasets, and CLI commands for all currently implemented scenarios:

| Scenario | Name | Status |
|---:|---|---|
| **1** | Single Human + Champion + Challenger (`2-model-paired`) | Implemented |
| **2** | Multiple Humans + Champion + Challenger (`2-model-paired`) | Implemented |
| **3** | Single Human + 1 Model Cold Start (`1-model`) | Implemented |
| **4** | Multiple Humans + 1 Model Cold Start (`1-model`) | Implemented |
| **14** | Deterministic Rules / Assertions + 1 or 2 Models | Implemented (Partial: exact-match & numeric rule scoring) |
| **15** | Multi-Dimensional / Non-Inferiority Safeguards ($-\Delta$) | Implemented |
| **16** | Multi-Slice / Subgroup Evaluation (Holm-Bonferroni) | Implemented |
| **19** | Unpaired / Shadow Traffic Comparison (`2-model-unpaired`) | Implemented |

For the full 20-scenario capability matrix, see [capability_matrix.md](../knowledge_base/capabilities/capability_matrix.md), for `.env` / `--explain` setup see [env_setup.md](env_setup.md), and for quick verification commands, see [commands.md](../commands.md).
