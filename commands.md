# `apoptosis` Test & Verification Commands

Reference of all commands to run the test suite, quality checks, CLI workflows, and capability-by-capability verification across the 20 scenarios defined in [capability_matrix.md](knowledge_base/capabilities/capability_matrix.md).

> **Note:** All commands below assume you are in the repository root (`/Users/akshayrajukulkarni/Documents/pycharm_projects/apoptosis`).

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

Implemented execution paths in `apoptosis.evaluation.runner` (`evaluate_from_config`) cover **Scenarios 1, 3, 14 (partial), and 16** (with `apoptosis compare` also supporting Scenario 1 directly).

### `apoptosis compare` (Scenario 1 — Paired Champion vs. Challenger)

```bash
# Exact-match comparison against human annotations (returns exit 0 = SHIP, 1 = DO NOT SHIP)
uv run apoptosis compare \
  --input data/sample_eval.csv \
  --config evaluation_config.yaml \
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

# Deterministic rule/label exact-match comparison (JSON; returns SHIP)
uv run apoptosis compare \
  --input data/sample_rules.json \
  --mode exact-match \
  --config evaluation_config.yaml \
  --json

# Numeric paired latency comparison with lower-is-better (ms)
uv run apoptosis compare \
  --input data/sample_latency_slices.csv \
  --mode scores \
  --lower-is-better \
  --json
```

### `apoptosis plan` (Capability & Scenario Resolution)

```bash
# Inspect EvaluationConfig + validate columns against data/sample_eval.csv
uv run apoptosis plan --config evaluation_config.yaml

# JSON output
uv run apoptosis plan --config evaluation_config.yaml --json

# Resolve capabilities from config without loading the data source
uv run apoptosis plan --config evaluation_config.yaml --no-validate-data
```

### `apoptosis evaluate` (Config-Driven Evaluation Pipeline)

```bash
# Run Scenario 1 (paired exact-match) from evaluation_config.yaml
uv run apoptosis evaluate --config evaluation_config.yaml --json

# Human-readable report (exit 0 = SHIP, 1 = DO NOT SHIP)
uv run apoptosis evaluate --config evaluation_config.yaml
```

### Scenario 3 (Cold Start), Scenario 14 (Rules), & Scenario 16 (Multi-Slice Holm-Bonferroni) via `apoptosis evaluate`

`evaluation_config.yaml` defaults to Scenario 1 (`data/sample_eval.csv`). To exercise Scenarios 3, 14, or 16 via `apoptosis evaluate`, point a config at `data/sample_cold_start.csv`, `data/sample_rules.json`, `data/sample_scores.csv`, or `data/sample_latency_slices.csv`:

```bash
# Scenario 3 (1-model cold start on data/sample_cold_start.csv -> SHIP)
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
uv run apoptosis evaluate --config /tmp/apoptosis_cold_start.yaml --json

# Scenario 3 + Scenario 16 (cold start + cohort slices -> DO NOT SHIP on 'new_store')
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
uv run apoptosis evaluate --config /tmp/apoptosis_cold_start_slices.yaml --json

# Scenario 1 + Scenario 16 with higher_is_better: false (latency ms -> DO NOT SHIP on 'apac')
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
uv run apoptosis evaluate --config /tmp/apoptosis_latency_slices.yaml --json

# Run all sample dataset pipeline checks via pytest
.venv/bin/pytest -k "test_sample_datasets_evaluate_from_config"

# Scenario 3 (1-model cold start vs. target_floor)
.venv/bin/pytest -k "test_evaluate_from_config_single_model_cold_start"

# Scenario 16 (multi-slice Holm-Bonferroni on data/sample_scores.csv)
.venv/bin/pytest -k "test_evaluate_slices_catches_cannibalization or test_evaluate_from_config_with_slices or test_cold_start_with_slices_runs_scenario_16"
```

---

## 3. Capability-by-Capability Reference (Scenarios 1–20)

Every scenario in `knowledge_base/capabilities/capability_matrix.md` is resolved by `resolve_capabilities()` (`src/apoptosis/capabilities.py`) and covered by `tests/test_capabilities.py::test_resolve_all_20_scenarios`.

- **`[Implemented]`**: Executable end-to-end via `apoptosis compare` / `apoptosis evaluate` and unit-tested.
- **`[Implemented - Partial]`**: `exact-match` / numeric scoring path works in `evaluate_from_config`; full programmatic rule assertions (JSON schema, SQL exec, regex, citations) are not yet implemented.
- **`[Plan Only / Planned]`**: Capability resolution & check planning (`apoptosis plan` / `resolve_capabilities`) are implemented and tested; runtime statistical/grader execution in `evaluate_from_config` is pending (`unsupported_scenarios`).

| # | Scenario | Status | Command(s) to Test |
|---:|---|---|---|
| 1 | Single Human + Champion + Challenger | `[Implemented]` | `uv run apoptosis evaluate --config evaluation_config.yaml --json` <br> `uv run apoptosis compare --input data/sample_eval.csv --config evaluation_config.yaml --json` <br> `.venv/bin/pytest -k "test_cli_plan_and_evaluate_with_evaluation_config or test_clear_improvement_ships"` |
| 2 | Multiple Humans + Champion + Challenger | `[Plan Only / Planned]` | `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `human_raters=3`) <br> `.venv/bin/pytest tests/test_capabilities.py -k "test_load_capability_config_yaml"` |
| 3 | Single Human + 1 Model (Cold Start) | `[Implemented]` | `data/sample_cold_start.csv` via `apoptosis evaluate` (see above) <br> `.venv/bin/pytest tests/test_evaluation_pipeline.py -k "test_evaluate_from_config_single_model_cold_start or test_sample_datasets_evaluate_from_config"` <br> `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `has_champion=False, human_raters=1`) |
| 4 | Multiple Humans + 1 Model (Cold Start) | `[Plan Only / Planned]` | `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `has_champion=False, human_raters=3`) |
| 5 | LLM-as-a-Judge + Champion + Challenger | `[Plan Only / Planned]` | `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios or test_llm_judge_without_position_swap_warns"` |
| 6 | LLM-as-a-Judge + 1 Model (Cold Start) | `[Plan Only / Planned]` | `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `has_champion=False, llm_judges=1`) |
| 7 | LLM Judge + Single Human + Champion + Challenger | `[Plan Only / Planned]` | `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `human_raters=1, llm_judges=1`) |
| 8 | LLM Judge + Multiple Humans + Champion + Challenger | `[Plan Only / Planned]` | `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `human_raters=3, llm_judges=1`) |
| 9 | LLM Judge + Multiple Humans + 1 Model | `[Plan Only / Planned]` | `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `has_champion=False, human_raters=3, llm_judges=1`) |
| 10 | Multi-Judge Ensemble (LLM Jury) + Champion + Challenger | `[Plan Only / Planned]` | `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `llm_judges=3`) |
| 11 | Actual Outcome vs. Forecast (Champion + Challenger) | `[Plan Only / Planned]` | `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `has_ground_truth_numeric=True`) |
| 12 | Actual Outcome Subject to Stockout vs. Forecast | `[Plan Only / Planned]` | `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `has_censored_outcomes=True`) |
| 13 | Actual Labels vs. Classification / Ranking | `[Plan Only / Planned]` | `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `has_ground_truth_labels=True`) |
| 14 | Deterministic Rules / Assertions + 1 or 2 Models | `[Implemented - Partial]` | `uv run apoptosis compare --input data/sample_rules.json --mode exact-match --config evaluation_config.yaml --json` <br> `uv run apoptosis compare --input data/sample_eval.csv --mode exact-match --config evaluation_config.yaml` <br> `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `has_deterministic_rules=True`) |
| 15 | Multi-Dimensional / Non-Inferiority Eval | `[Plan Only / Planned]` | `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `has_secondary_metrics=True`) |
| 16 | Multi-Slice / Subgroup Evaluation (Holm-Bonferroni) | `[Implemented]` | `data/sample_cold_start.csv` & `data/sample_latency_slices.csv` via `apoptosis evaluate` (see above) <br> `.venv/bin/pytest tests/test_evaluation_pipeline.py -k "test_holm_bonferroni or test_evaluate_slices_catches_cannibalization or test_evaluate_from_config_with_slices or test_cold_start_with_slices_runs_scenario_16 or test_sample_datasets_evaluate_from_config"` |
| 17 | Quality vs. Efficiency (Pareto Eval) | `[Plan Only / Planned]` | `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `has_efficiency_metrics=True`) |
| 18 | Agentic / Multi-Step Trajectory Eval | `[Plan Only / Planned]` | `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `has_agent_trajectory=True`) |
| 19 | Unpaired / Shadow Traffic Comparison | `[Plan Only / Planned]` | `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `paired_items=False, human_raters=1`) |
| 20 | Label-Free Distribution Drift Check | `[Plan Only / Planned]` | `.venv/bin/pytest tests/test_capabilities.py -k "test_resolve_all_20_scenarios"` (case: `{}` -> `LABEL_FREE_DRIFT`) |

### Quick Run: All 20 Scenario Resolution Tests

```bash
.venv/bin/pytest tests/test_capabilities.py
```

### Quick Run: All Implemented Pipeline & CLI Tests

```bash
.venv/bin/pytest tests/test_evaluation_pipeline.py tests/test_cli.py tests/test_comparator.py
```
