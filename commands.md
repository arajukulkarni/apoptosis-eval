# `apoptosis` Test & Verification Commands

Reference of all commands to run the test suite, quality checks, CLI workflows, and capability-by-capability verification across the 20 scenarios defined in [capability_matrix.md](knowledge_base/capabilities/capability_matrix.md).

> **Note:** All commands below assume you are in the repository root (`/Users/akshayrajukulkarni/Documents/pycharm_projects/apoptosis-eval`).
>
> **Using the PyPI package (`pip install apoptosis-eval`) outside this repo?** See [apoptosis-eval-commands.md](apoptosis-eval-commands.md) for standalone `apoptosis` CLI and `uvx` commands.

---

## 1. Full Test Suite & Quality Checks

Run the full unit + adversarial suite, linter, and type checker:

```bash
# Full test suite
.venv/bin/pytest

# Adversarial tests only
.venv/bin/pytest tests/adversarial

# Linter (ruff)
.venv/bin/ruff check src tests

# Type checker (mypy)
.venv/bin/mypy src
```

---

## 2. CLI Commands for Implemented Capabilities

### CLI Exit Codes

| Exit Code | Meaning |
|---:|---|
| `0` | **`SHIP`** — all release gates passed |
| `1` | **`DO NOT SHIP`** — regression, inferiority, or quality/agreement gate failed |
| `2` | **Usage / Config Error** — invalid CLI flags or configuration (Click `UsageError`) |
| `3` | **`INCONCLUSIVE`** — insufficient sample size / power (`MDE > margin` or small slice) to certify |

### Sample-Size & Power Planning (`apoptosis plan --power`)

```bash
# Compute required sample size per slice and total N from an explicit SD
uv run apoptosis plan --power --target-mde 0.05 --n-slices 10 --sd 0.45
uv run apoptosis plan --power --target-mde 0.05 --n-slices 10 --sd 0.45 --json

# Estimate pilot SD from an EvaluationConfig dataset
uv run apoptosis plan --power --config evaluation_config.yaml --target-mde 0.05 --n-slices 4
```

### `INCONCLUSIVE` & `small_slice_policy` Examples (Scenario 15 / 16)

```bash
# 1. Underpowered / noisy slice (segment_c has n=12, CI straddles -margin and MDE > margin -> exit 3 = INCONCLUSIVE)
cat <<'EOF' > /tmp/apoptosis_insufficient_slices.yaml
data:
  source:
    uri: data/sample_insufficient_slices.csv
  columns:
    champion_col: champion_score
    challenger_col: challenger_score
    slice_col: segment
hyperparameters:
  alpha: 0.05
  n_bootstrap: 300
  seed: 42
EOF
uv run apoptosis evaluate --config /tmp/apoptosis_insufficient_slices.yaml --short
uv run apoptosis evaluate --config /tmp/apoptosis_insufficient_slices.yaml --short --json

# 2. Small slice below min_slice_n=2 (segment_rare has n=1 under small_slice_policy: inconclusive -> exit 3 = INCONCLUSIVE)
cat <<'EOF' > /tmp/apoptosis_insufficient_small_slice.yaml
data:
  source:
    uri: data/sample_insufficient_small_slice.csv
  columns:
    champion_col: champion_score
    challenger_col: challenger_score
    slice_col: segment
hyperparameters:
  alpha: 0.05
  n_bootstrap: 300
  seed: 42
EOF
uv run apoptosis evaluate --config /tmp/apoptosis_insufficient_small_slice.yaml --short
uv run apoptosis evaluate --config /tmp/apoptosis_insufficient_small_slice.yaml --short --json

# Override small_slice_policy / min_slice_n in evaluation_config.yaml:
#   hyperparameters:
#     min_slice_n: 10
#     small_slice_policy: inconclusive   # or: merge_other | warn_skip
#     min_n: 30
#     power: 0.80
# Run evaluation (returns exit code 3 when verdict is INCONCLUSIVE):
uv run apoptosis evaluate --config evaluation_config.yaml --short
uv run apoptosis evaluate --config evaluation_config.yaml --long --json
```

> **Tip (`--short` / `--long`):** Both `apoptosis compare` and `apoptosis evaluate` support `--short` (key results only, works with or without `--json`) and `--long` (full detailed output, default). Passing both `--short` and `--long` raises a usage error (exit `2`).
>
> **Tip (`--explain` & `.env`):** Both `apoptosis compare` and `apoptosis evaluate` also support `--explain` (works with `--short`, `--long`, and `--json`) to append a plain-English LLM explanation and print the actual model used (`Explanation (<model>):` in text, `"explanation_model"` in JSON). Copy `.env.example` to `.env` and set `LLM_API_KEY`, `LLM_BASE_URL`, and `LLM_MODEL` (or export them in your environment).

Implemented execution paths in `apoptosis.evaluation.runner` (`evaluate_from_config`) cover **Scenarios 1, 2, 3, 4, 14, 15, 16, and 19** (with `apoptosis compare` also supporting Scenario 1 directly).

### Scenario 1: Single Human + Champion + Challenger

```bash
# Exact-match comparison against human annotations (returns exit 0 = SHIP, 1 = DO NOT SHIP)
uv run apoptosis compare \
  --input data/sample_eval.csv \
  --config evaluation_config.yaml \
  --short
uv run apoptosis compare \
  --input data/sample_eval.csv \
  --config evaluation_config.yaml \
  --short \
  --explain
uv run apoptosis compare \
  --input data/sample_eval.csv \
  --config evaluation_config.yaml \
  --short \
  --json
uv run apoptosis compare \
  --input data/sample_eval.csv \
  --config evaluation_config.yaml \
  --short \
  --json \
  --explain
uv run apoptosis compare \
  --input data/sample_eval.csv \
  --config evaluation_config.yaml \
  --long
uv run apoptosis compare \
  --input data/sample_eval.csv \
  --config evaluation_config.yaml \
  --long \
  --json

# Numeric paired scores comparison (auto-detects numeric scores; shows regression on sample_scores.csv)
uv run apoptosis compare \
  --input data/sample_scores.csv \
  --mode scores \
  --config evaluation_config.yaml \
  --json

# Pairwise human preference comparison (JSONL)
uv run apoptosis compare \
  --input data/sample_prefs.jsonl \
  --mode pairwise \
  --config evaluation_config.yaml \
  --json

# Numeric paired latency comparison with lower-is-better (ms)
uv run apoptosis compare \
  --input data/sample_latency_slices.csv \
  --mode scores \
  --lower-is-better \
  --json

# Inspect EvaluationConfig + validate columns against data/sample_eval.csv
uv run apoptosis plan --config evaluation_config.yaml
uv run apoptosis plan --config evaluation_config.yaml --json
uv run apoptosis plan --config evaluation_config.yaml --no-validate-data

# Config-driven evaluation pipeline (exit 0 = SHIP, 1 = DO NOT SHIP)
uv run apoptosis evaluate --config evaluation_config.yaml --short
uv run apoptosis evaluate --config evaluation_config.yaml --short --explain
uv run apoptosis evaluate --config evaluation_config.yaml --short --json
uv run apoptosis evaluate --config evaluation_config.yaml --short --json --explain
uv run apoptosis evaluate --config evaluation_config.yaml --long
uv run apoptosis evaluate --config evaluation_config.yaml --long --json

# Scenario 1 unit & CLI tests
.venv/bin/pytest -k "test_cli_plan_and_evaluate_with_evaluation_config or test_clear_improvement_ships"
```

### Scenario 2: Multiple Humans + Champion + Challenger (2 Models)

> **When to use:** Compare **2 models** (Champion + Challenger) gated by `>= 2` human raters. For 1 model (no Champion needed), see Scenario 4; for 0-model human-only auditing, use `run_human_panel_check()` directly (shown under Scenario 4).

```bash
# Multi-human panel agreement + paired Champion vs. Challenger on data/sample_multi_human.csv (-> SHIP, flags human_3 as outlier)
cat <<'EOF' > /tmp/apoptosis_multi_human.yaml
data:
  source:
    uri: data/sample_multi_human.csv
  columns:
    champion_col: champion_output
    challenger_col: challenger_output
    human_annotation_cols: [human_1, human_2, human_3]
hyperparameters:
  min_rater_agreement: 0.4
  alpha: 0.05
  n_bootstrap: 300
  seed: 42
EOF
uv run apoptosis evaluate --config /tmp/apoptosis_multi_human.yaml --short
uv run apoptosis evaluate --config /tmp/apoptosis_multi_human.yaml --short --json
uv run apoptosis evaluate --config /tmp/apoptosis_multi_human.yaml --long
uv run apoptosis evaluate --config /tmp/apoptosis_multi_human.yaml --long --json

# Scenario 2 unit & pipeline tests
.venv/bin/pytest tests/test_agreement.py tests/test_human_panel.py
.venv/bin/pytest tests/test_evaluation_pipeline.py -k "scenario_2 or multi_human"
```

### Scenario 3: Single Human + 1 Model (Cold Start)

```bash
# 1-model cold start against target_floor on data/sample_cold_start.csv (-> SHIP)
cat <<'EOF' > /tmp/apoptosis_cold_start.yaml
data:
  source:
    uri: data/sample_cold_start.csv
  columns:
    challenger_col: challenger_output
    human_annotation_cols: [human_annotation]
hyperparameters:
  target_floor: 0.50
  alpha: 0.05
  n_bootstrap: 200
  seed: 42
EOF
uv run apoptosis evaluate --config /tmp/apoptosis_cold_start.yaml --short
uv run apoptosis evaluate --config /tmp/apoptosis_cold_start.yaml --short --json
uv run apoptosis evaluate --config /tmp/apoptosis_cold_start.yaml --long
uv run apoptosis evaluate --config /tmp/apoptosis_cold_start.yaml --long --json

# Scenario 3 unit & pipeline tests
.venv/bin/pytest tests/test_evaluation_pipeline.py -k "test_evaluate_from_config_single_model_cold_start or test_sample_datasets_evaluate_from_config"
```

### Scenario 4: Multiple Humans + 1 Model (Cold Start, No Champion Needed)

> **When to use:** Gate **1 model** (`challenger_col` or `champion_col`, no Champion needed) against `target_floor` using `>= 2` human raters. For 0-model human-only auditing without any model columns, run `run_human_panel_check()` directly.

```bash
# Multi-human panel agreement + 1-model cold start against target_floor on data/sample_multi_human.csv (-> SHIP)
cat <<'EOF' > /tmp/apoptosis_multi_human_cold_start.yaml
data:
  source:
    uri: data/sample_multi_human.csv
  columns:
    challenger_col: challenger_output
    human_annotation_cols: [human_1, human_2, human_3]
hyperparameters:
  target_floor: 0.60
  min_rater_agreement: 0.4
  alpha: 0.05
  n_bootstrap: 300
  seed: 42
EOF
uv run apoptosis evaluate --config /tmp/apoptosis_multi_human_cold_start.yaml --short
uv run apoptosis evaluate --config /tmp/apoptosis_multi_human_cold_start.yaml --short --json
uv run apoptosis evaluate --config /tmp/apoptosis_multi_human_cold_start.yaml --long
uv run apoptosis evaluate --config /tmp/apoptosis_multi_human_cold_start.yaml --long --json

# Scenario 4 unit & pipeline tests
.venv/bin/pytest tests/test_evaluation_pipeline.py -k "scenario_4 or multi_human"

# Standalone 0-model human-panel audit (no model columns required)
.venv/bin/python -c "import pandas as pd; from apoptosis.checks.human_panel import run_human_panel_check; df = pd.read_csv('data/sample_multi_human.csv'); r = run_human_panel_check(df[['human_1', 'human_2', 'human_3']]); print(r.verdict, r.primary_agreement_metric, round(r.primary_agreement_score, 4), r.outlier_raters)"
```

### Scenario 14: Deterministic Rules / Assertions

```bash
# Deterministic rule/label exact-match comparison (JSON; returns SHIP)
uv run apoptosis compare \
  --input data/sample_rules.json \
  --mode exact-match \
  --config evaluation_config.yaml \
  --short
uv run apoptosis compare \
  --input data/sample_rules.json \
  --mode exact-match \
  --config evaluation_config.yaml \
  --short \
  --json
uv run apoptosis compare \
  --input data/sample_rules.json \
  --mode exact-match \
  --config evaluation_config.yaml \
  --long \
  --json

# Exact-match comparison on CSV
uv run apoptosis compare \
  --input data/sample_eval.csv \
  --mode exact-match \
  --config evaluation_config.yaml \
  --short
uv run apoptosis compare \
  --input data/sample_eval.csv \
  --mode exact-match \
  --config evaluation_config.yaml \
  --long

# Scenario 14 capability resolution test (case: has_deterministic_rules=True)
.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"
```

### Scenario 15: Multi-Dimensional Non-Inferiority Safeguards (-Delta)

```bash
# Multi-dimensional non-inferiority safeguards on data/sample_safeguards.csv (-> DO NOT SHIP on hallucination)
cat <<'EOF' > /tmp/apoptosis_safeguards.yaml
data:
  source:
    uri: data/sample_safeguards.csv
  columns:
    champion_col: champion_output
    challenger_col: challenger_output
    human_annotation_cols: [human_annotation]
    safeguards:
      - name: safety
        champion_col: champion_safety
        challenger_col: challenger_safety
        higher_is_better: true
      - name: hallucination
        champion_col: champion_hallucination
        challenger_col: challenger_hallucination
        higher_is_better: false
        margin: 0.05
hyperparameters:
  alpha: 0.05
  n_bootstrap: 300
  seed: 42
EOF
uv run apoptosis evaluate --config /tmp/apoptosis_safeguards.yaml --short
uv run apoptosis evaluate --config /tmp/apoptosis_safeguards.yaml --short --explain
uv run apoptosis evaluate --config /tmp/apoptosis_safeguards.yaml --short --json
uv run apoptosis evaluate --config /tmp/apoptosis_safeguards.yaml --short --json --explain
uv run apoptosis evaluate --config /tmp/apoptosis_safeguards.yaml --long
uv run apoptosis evaluate --config /tmp/apoptosis_safeguards.yaml --long --json

# Scenario 15 unit, adversarial, & pipeline tests
.venv/bin/pytest tests/test_non_inferiority.py tests/adversarial/test_adversarial_non_inferiority.py
.venv/bin/pytest tests/test_evaluation_pipeline.py -k "non_inferiority or safeguard or scenario_15"
```

### Scenario 16: Multi-Slice / Subgroup Evaluation (Holm-Bonferroni)

```bash
# Cold start + cohort slices on data/sample_cold_start.csv (-> DO NOT SHIP on 'cohort_c')
cat <<'EOF' > /tmp/apoptosis_cold_start_slices.yaml
data:
  source:
    uri: data/sample_cold_start.csv
  columns:
    challenger_col: challenger_output
    human_annotation_cols: [human_annotation]
    slice_col: cohort
hyperparameters:
  target_floor: 0.50
  alpha: 0.05
  n_bootstrap: 200
  seed: 42
EOF
uv run apoptosis evaluate --config /tmp/apoptosis_cold_start_slices.yaml --short
uv run apoptosis evaluate --config /tmp/apoptosis_cold_start_slices.yaml --short --json
uv run apoptosis evaluate --config /tmp/apoptosis_cold_start_slices.yaml --long
uv run apoptosis evaluate --config /tmp/apoptosis_cold_start_slices.yaml --long --json

# Paired latency slices with higher_is_better: false on data/sample_latency_slices.csv (-> DO NOT SHIP on 'apac')
cat <<'EOF' > /tmp/apoptosis_latency_slices.yaml
data:
  source:
    uri: data/sample_latency_slices.csv
  columns:
    champion_col: champion_output
    challenger_col: challenger_output
    human_annotation_cols: [champion_output]
    slice_col: region
hyperparameters:
  metric_name: latency_ms
  higher_is_better: false
  alpha: 0.05
  n_bootstrap: 200
  seed: 42
EOF
uv run apoptosis evaluate --config /tmp/apoptosis_latency_slices.yaml --short
uv run apoptosis evaluate --config /tmp/apoptosis_latency_slices.yaml --short --json
uv run apoptosis evaluate --config /tmp/apoptosis_latency_slices.yaml --long
uv run apoptosis evaluate --config /tmp/apoptosis_latency_slices.yaml --long --json

# Scenario 16 unit & pipeline tests
.venv/bin/pytest tests/test_evaluation_pipeline.py -k "test_holm_bonferroni or test_evaluate_slices_catches_cannibalization or test_evaluate_from_config_with_slices or test_cold_start_with_slices_runs_scenario_16 or test_sample_datasets_evaluate_from_config"
```

### Scenario 19: Unpaired / Shadow Traffic Comparison

```bash
# Unpaired shadow-traffic comparison on data/sample_unpaired.csv (-> SHIP)
cat <<'EOF' > /tmp/apoptosis_unpaired.yaml
data:
  source:
    uri: data/sample_unpaired.csv
  columns:
    champion_col: champion_output
    challenger_col: challenger_output
    paired_items: false
    human_annotation_cols: [champion_output]
hyperparameters:
  metric_name: shadow_score
  alpha: 0.05
  n_bootstrap: 400
  seed: 42
EOF
uv run apoptosis evaluate --config /tmp/apoptosis_unpaired.yaml --short
uv run apoptosis evaluate --config /tmp/apoptosis_unpaired.yaml --short --json
uv run apoptosis evaluate --config /tmp/apoptosis_unpaired.yaml --long
uv run apoptosis evaluate --config /tmp/apoptosis_unpaired.yaml --long --json

# Scenario 19 unit & pipeline tests
.venv/bin/pytest tests/test_unpaired.py
.venv/bin/pytest tests/test_evaluation_pipeline.py -k "scenario_19"
```

---

## 3. Capability-by-Capability Reference (Scenarios 1–20)

Every scenario in `knowledge_base/capabilities/capability_matrix.md` is resolved by `resolve_capabilities()` (`src/apoptosis/capabilities.py`) and covered by `tests/test_capabilities.py::test_resolve_all_20_scenarios`.

- **`[Implemented]`**: Executable end-to-end via `apoptosis compare` / `apoptosis evaluate` and unit-tested.
- **`[Plan Only / Planned]`**: Capability resolution & check planning (`apoptosis plan` / `resolve_capabilities`) are implemented and tested; runtime statistical/grader execution in `evaluate_from_config` is pending (`unsupported_scenarios`).

| # | Scenario | Status | Command(s) to Test |
|---:|---|---|---|
| 1 | Single Human + Champion + Challenger | `[Implemented]` | `uv run apoptosis evaluate --config evaluation_config.yaml --json` <br> `uv run apoptosis compare --input data/sample_eval.csv --config evaluation_config.yaml --json` <br> `.venv/bin/pytest -k "test_cli_plan_and_evaluate_with_evaluation_config or test_clear_improvement_ships"` |
| 2 | Multiple Humans + Champion + Challenger | `[Implemented]` | `data/sample_multi_human.csv` via `apoptosis evaluate` (see above) <br> `.venv/bin/pytest tests/test_agreement.py tests/test_human_panel.py` <br> `.venv/bin/pytest tests/test_evaluation_pipeline.py -k "scenario_2 or multi_human"` |
| 3 | Single Human + 1 Model (Cold Start) | `[Implemented]` | `data/sample_cold_start.csv` via `apoptosis evaluate` (see above) <br> `.venv/bin/pytest tests/test_evaluation_pipeline.py -k "test_evaluate_from_config_single_model_cold_start or test_sample_datasets_evaluate_from_config"` <br> `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `has_champion=False, human_raters=1`) |
| 4 | Multiple Humans + 1 Model (Cold Start) | `[Implemented]` | `data/sample_multi_human.csv` via `apoptosis evaluate` (see above) <br> `.venv/bin/pytest tests/test_evaluation_pipeline.py -k "scenario_4 or multi_human"` |
| 5 | LLM-as-a-Judge + Champion + Challenger | `[Plan Only / Planned]` | `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios or test_llm_judge_without_position_swap_warns"` |
| 6 | LLM-as-a-Judge + 1 Model (Cold Start) | `[Plan Only / Planned]` | `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `has_champion=False, llm_judges=1`) |
| 7 | LLM Judge + Single Human + Champion + Challenger | `[Plan Only / Planned]` | `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `human_raters=1, llm_judges=1`) |
| 8 | LLM Judge + Multiple Humans + Champion + Challenger | `[Plan Only / Planned]` | `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `human_raters=3, llm_judges=1`) |
| 9 | LLM Judge + Multiple Humans + 1 Model | `[Plan Only / Planned]` | `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `has_champion=False, human_raters=3, llm_judges=1`) |
| 10 | Multi-Judge Ensemble (LLM Jury) + Champion + Challenger | `[Plan Only / Planned]` | `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `llm_judges=3`) |
| 11 | Actual Outcome vs. Forecast (Champion + Challenger) | `[Plan Only / Planned]` | `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `has_ground_truth_numeric=True`) |
| 12 | Actual Outcome Subject to Stockout vs. Forecast | `[Plan Only / Planned]` | `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `has_censored_outcomes=True`) |
| 13 | Actual Labels vs. Classification / Ranking | `[Plan Only / Planned]` | `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `has_ground_truth_labels=True`) |
| 14 | Deterministic Rules / Assertions + 1 or 2 Models | `[Implemented]` | `uv run apoptosis compare --input data/sample_rules.json --mode exact-match --config evaluation_config.yaml --json` <br> `uv run apoptosis compare --input data/sample_eval.csv --mode exact-match --config evaluation_config.yaml` <br> `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `has_deterministic_rules=True`) |
| 15 | Multi-Dimensional / Non-Inferiority Eval | `[Implemented]` | `uv run apoptosis evaluate --config /tmp/apoptosis_safeguards.yaml --json` <br> `.venv/bin/pytest tests/test_non_inferiority.py tests/adversarial/test_adversarial_non_inferiority.py` <br> `.venv/bin/pytest tests/test_evaluation_pipeline.py -k "scenario_15 or safeguard"` |
| 16 | Multi-Slice / Subgroup Evaluation (Holm-Bonferroni) | `[Implemented]` | `data/sample_cold_start.csv` & `data/sample_latency_slices.csv` via `apoptosis evaluate` (see above) <br> `.venv/bin/pytest tests/test_evaluation_pipeline.py -k "test_holm_bonferroni or test_evaluate_slices_catches_cannibalization or test_evaluate_from_config_with_slices or test_cold_start_with_slices_runs_scenario_16 or test_sample_datasets_evaluate_from_config"` |
| 17 | Quality vs. Efficiency (Pareto Eval) | `[Plan Only / Planned]` | `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `has_efficiency_metrics=True`) |
| 18 | Agentic / Multi-Step Trajectory Eval | `[Plan Only / Planned]` | `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `has_agent_trajectory=True`) |
| 19 | Unpaired / Shadow Traffic Comparison | `[Implemented]` | `.venv/bin/pytest tests/test_unpaired.py` <br> `.venv/bin/pytest tests/test_evaluation_pipeline.py -k "scenario_19"` |
| 20 | Label-Free Distribution Drift Check | `[Plan Only / Planned]` | `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `{}` -> `LABEL_FREE_DRIFT`) |

### Quick Run: All 20 Scenario Resolution Tests

```bash
.venv/bin/pytest tests/test_capabilities.py
```

### Quick Run: All Implemented Pipeline & CLI Tests

```bash
.venv/bin/pytest tests/test_evaluation_pipeline.py tests/test_cli.py tests/test_comparator.py tests/test_non_inferiority.py
```
