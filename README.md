# apoptosis

**apoptosis** is a capability-driven automated release-gating engine (**`SHIP`** vs. **`DO NOT SHIP`** vs. **`INCONCLUSIVE`**) for machine learning models, AI agents, and LLM pipelines.

Instead of leaving deployment decisions to gut instinct or static accuracy averages that hide catastrophic edge cases, `apoptosis` sits inside your CI/CD pipeline (GitHub Actions, GitLab CI, Databricks workflows) and composes orthogonal evaluation capabilities along four axes (see [capability_matrix.md](knowledge_base/capabilities/capability_matrix.md)):

1. **Evaluation Topology:** `1-model` (cold start), `2-model-paired`, `2-model-unpaired` (shadow), `label-free-drift` *(planned)*
2. **Grader / Oracle:** `single-human`, `multi-human`, `llm-judge`, `llm-jury`, `deterministic-rules`, `ground-truth-numeric`, `ground-truth-censored`, `ground-truth-classification`, `agent-trajectory`
3. **Gate Objective:** `superiority`, `target-floor`, `non-inferiority`, `pareto-sla`
4. **Cross-Cutting Modifiers:** `multi-slice` (Holm-Bonferroni), `multi-dimensional`

### Implemented Scenarios (`1, 2, 3, 4, 14, 15, 16, 19`)

All 8 implemented scenarios are executable end-to-end via `apoptosis evaluate` / `apoptosis compare` (see [docs/scenarios_implemented.md](docs/scenarios_implemented.md) and [capability_matrix.md](knowledge_base/capabilities/capability_matrix.md)):

- **Scenario 1:** Single Human + Champion + Challenger (`2-model-paired`)
- **Scenario 2:** Multiple Humans + Champion + Challenger (`2-model-paired`, `multi-human` reliability + consensus; 2 models)
- **Scenario 3:** Single Human + 1 Model Cold Start (`1-model`)
- **Scenario 4:** Multiple Humans + 1 Model Cold Start (`1-model`, `multi-human` reliability + consensus; 1 model, no Champion needed)
- **Scenario 14:** Deterministic Rules / Assertions + 1 or 2 Models (`deterministic-rules`)
- **Scenario 15:** Multi-Dimensional / Non-Inferiority Safeguards ($-\Delta$)
- **Scenario 16:** Multi-Slice / Subgroup Evaluation (Holm-Bonferroni)
- **Scenario 19:** Unpaired / Shadow Traffic Comparison (`2-model-unpaired`)

---

## Architecture (3-Layer Separation)

1. **`apoptosis.stats` — Pure Statistical Primitives**
   - Paired differences, standard error, Cohen's $d_z$, paired bootstrap confidence intervals, null-shifted bootstrap $p$-values, Holm-Bonferroni FWER multiple-testing correction, inter-rater agreement (Cohen's $\kappa$, Fleiss' $\kappa$, Krippendorff's $\alpha$), and unpaired two-sample bootstrap/permutation statistics.
2. **`apoptosis.checks` — Release-Gate Checks & Decision Logic**
   - Combines statistical primitives with `ComparisonConfig` thresholds to produce `ComparisonResult` / `SliceReport` and `GateVerdict` (`SHIP` vs. `DO NOT SHIP`) for paired comparisons, multi-human panel reliability checks (`run_human_panel_check()`, used in Scenarios 2 & 4 and also callable standalone for 0-model human-panel audits), cold-start target checks, unpaired shadow-traffic comparisons, non-inferiority safeguards, and multi-slice regression checks.
3. **`apoptosis.evaluation` — Capability-Driven Orchestration**
   - Resolves `EvaluationConfig` + data sources (`csv`, `json`, `jsonl`, `parquet`, `mlflow://`, `opik://`) via `apoptosis.capabilities` into an executable plan (`summarize_plan`, `evaluate_from_config`).

---

## 0.2.2 Release Notes

- **Packaging & Licensing:** Added the `Apache-2.0` [LICENSE](LICENSE) file to the repository and PyPI source/wheel distributions.

---

## 0.2.1 Release Notes

- **In-Memory & Spark DataFrame API (`evaluate(cfg, data=df)`):** Run `EvaluationConfig` gates directly on a `pandas.DataFrame` or PySpark DataFrame (automatically projecting only declared columns before `.toPandas()`), with `data.source` now optional when `data` is passed.
- **Databricks Runtime 16.4 LTS Compatibility:** Lowered dependency floor from `pandas>=2.0.0` to `pandas>=1.5.0` so `apoptosis-eval` installs cleanly on Databricks Runtime 16.4 LTS (`pandas 1.5.3`) and 17.3 LTS without forcing a `pandas` upgrade.
- **Databricks Example & Command Docs:** Added [examples/databricks/](examples/databricks/) (notebook-format script + runtime/air-gapped guide) and [apoptosis-eval-commands.md](apoptosis-eval-commands.md) for standalone PyPI CLI usage.
- **Statistical Calibration & Robustness Test Suite:** Added `tests/statistical/` covering Monte Carlo paired/unpaired calibration, reference values, non-inferiority slices, robustness, and CLI exit-code contracts.

---

## 0.2.0 Release Notes & Breaking Changes

- **`INCONCLUSIVE` Verdict & Exit Code `3`:** Underpowered non-inferiority safeguards and slices (or small slices under `small_slice_policy: inconclusive`) now return `GateVerdict.INCONCLUSIVE` instead of collapsing into `SHIP` or `DO NOT SHIP`. The CLI maps `SHIP -> 0`, `DO NOT SHIP -> 1`, `INCONCLUSIVE -> 3` (with `2` reserved for Click usage/config errors).
- **Slice Non-Inferiority Default (Scenario 16):** Each slice is now checked for both Holm-Bonferroni regression and non-inferiority against `-non_inferiority_margin` (default `0.05`), with per-slice MDE and `small_slice_policy` (`inconclusive` | `merge_other` | `warn_skip`) governed by `min_slice_n`.
- **MDE Reporting & Small-`n` Warnings:** All comparison results, safeguards, and slice reports include `mde` (Minimum Detectable Effect at configured `power`, default `0.80`) and emit `warnings` when `n < min_n` (default `30`).
- **Power & Sample-Size Planning (`apoptosis plan --power`):** Estimate required sample size per slice and total `N` from `--target-mde`, `--n-slices`, `--sd` (or pilot data via `--config`), `--alpha`, and `--target-power`.

---

## Installation

```bash
pip install apoptosis-eval
# Or with uv:
uv add apoptosis-eval

# With optional extras:
pip install "apoptosis-eval[parquet,mlflow,opik]"
```

For local development from source ([GitHub](https://github.com/arajukulkarni/apoptosis-eval)):

```bash
git clone https://github.com/arajukulkarni/apoptosis-eval.git
cd apoptosis-eval
uv sync
```

---

## Quickstart

> **Command Guides:** See [apoptosis-eval-commands.md](apoptosis-eval-commands.md) for standalone PyPI CLI commands (`pip install apoptosis-eval` → `apoptosis ...`), or [commands.md](commands.md) for local repository test & scenario verification commands.

### 1. CLI (`compare`, `plan`, `evaluate`)

#### `apoptosis compare`
Compare Champion vs. Challenger outputs or scores against human annotations and exit with `0` for **`SHIP`**, `1` for **`DO NOT SHIP`**, `2` for usage/config errors, or `3` for **`INCONCLUSIVE`**. Use `--short` for key results only or `--long` (default) for full output (works with both text and `--json`), and pass `--explain` to append a plain-English LLM explanation (printing the actual model used):

```bash
# Full output (default, equivalent to --long)
uv run apoptosis compare \
  --input data/sample_eval.csv \
  --config evaluation_config.yaml \
  --json

# Key results only (+ optional plain-English LLM explanation)
uv run apoptosis compare \
  --input data/sample_eval.csv \
  --config evaluation_config.yaml \
  --short \
  --explain
```

#### `apoptosis plan`
Inspect an `EvaluationConfig` YAML/JSON file and data source to preview resolved capabilities, scenarios, and checks, or run `--power` for statistical sample-size planning:

```bash
uv run apoptosis plan --config evaluation_config.yaml
uv run apoptosis plan --power --target-mde 0.05 --n-slices 10 --sd 0.45
```

#### `apoptosis evaluate`
Load evaluation records from a configured source (local file, `mlflow://`, or `opik://`), run the resolved checks, and output the release verdict (`0` for **`SHIP`**, `1` for **`DO NOT SHIP`**, `3` for **`INCONCLUSIVE`**). Supports `--short` (key results only) and `--long` (default full output) for both text and `--json`, plus `--explain` for a plain-English LLM summary (printing the actual model used):

```bash
# Full output (default, equivalent to --long)
uv run apoptosis evaluate --config evaluation_config.yaml --long --json

# Key results only (+ optional plain-English LLM explanation)
uv run apoptosis evaluate --config evaluation_config.yaml --short --explain
```

#### Plain-English Explanations (`--explain` & `.env` Setup)
Both `apoptosis compare` and `apoptosis evaluate` accept `--explain` (works with `--short`, `--long`, and `--json`) using any OpenAI-compatible `/chat/completions` endpoint. Copy `.env.example` to `.env` (or export the variables in your shell):

```bash
cp .env.example .env
```

Set the required variables in `.env`:
- `LLM_API_KEY`: API key for your OpenAI-compatible provider
- `LLM_BASE_URL`: Base URL (e.g., `https://api.openai.com/v1`)
- `LLM_MODEL`: Model identifier (e.g., `gpt-4o-mini`)

When `--explain` is enabled, `apoptosis` prints the actual model used in the response (`Explanation (<model>):` in text output, and `"explanation"` / `"explanation_model"` in `--json` output).

### 2. Python SDK

```python
import pandas as pd
from apoptosis import (
    ComparisonConfig,
    EvaluationConfig,
    GateVerdict,
    evaluate_from_config,
    run_paired_comparison_test,
)

# Direct paired score comparison
df = pd.read_csv("data/sample_scores.csv")
result = run_paired_comparison_test(
    df["champion_score"].to_numpy(),
    df["challenger_score"].to_numpy(),
    config=ComparisonConfig(alpha=0.05, n_bootstrap=2000, seed=42),
)
print(result.verdict)  # GateVerdict.SHIP or GateVerdict.DO_NOT_SHIP

# Config-driven capability evaluation
cfg = EvaluationConfig.from_file("evaluation_config.yaml")
report = evaluate_from_config(cfg)
print(report.verdict)
```

---

## Project Structure

```text
apoptosis/
├── pyproject.toml
├── Dockerfile
├── AGENTS.md
├── README.md
├── evaluation_config.yaml
├── knowledge_base/
│   └── capabilities/
│       └── capability_matrix.md
├── data/
│   ├── sample_cold_start.csv
│   ├── sample_eval.csv
│   ├── sample_latency_slices.csv
│   ├── sample_multi_human.csv
│   ├── sample_prefs.jsonl
│   ├── sample_rules.json
│   ├── sample_safeguards.csv
│   ├── sample_scores.csv
│   └── sample_unpaired.csv
├── src/
│   └── apoptosis/
│       ├── __init__.py
│       ├── capabilities.py
│       ├── config.py
│       ├── evaluator.py
│       ├── loaders.py
│       ├── models.py
│       ├── stats/          # Layer 1: pure statistical primitives
│       │   ├── agreement.py
│       │   ├── bootstrap.py
│       │   ├── comparator.py
│       │   ├── descriptive.py
│       │   ├── multiple_testing.py
│       │   ├── slices.py
│       │   └── unpaired.py
│       ├── checks/         # Layer 2: gate checks & decision logic
│       │   ├── decision.py
│       │   ├── human_panel.py
│       │   ├── non_inferiority.py
│       │   ├── paired.py
│       │   ├── slices.py
│       │   └── unpaired.py
│       ├── evaluation/     # Layer 3: config-driven orchestration & scoring
│       │   ├── runner.py
│       │   └── scoring.py
│       ├── cli/            # `apoptosis` CLI (`compare`, `plan`, `evaluate`)
│       ├── result_explainer/ # Plain-English `--explain` LLM client & prompt builder
│       ├── judge/          # Planned: LLM-as-a-Judge & calibration
│       ├── simulation/     # Planned: domain cost & censoring simulators
│       └── utils/          # Deterministic hashing & seed utilities
└── tests/
    ├── adversarial/
    ├── test_agreement.py
    ├── test_capabilities.py
    ├── test_cli.py
    ├── test_comparator.py
    ├── test_evaluation_pipeline.py
    ├── test_human_panel.py
    ├── test_non_inferiority.py
    ├── test_result_explainer.py
    └── test_unpaired.py
```

---

## Running Tests

```bash
uv run pytest                        # all tests, including the statistical suite (~2 min)
uv run pytest -m "not statistical"   # fast local loop; CI always runs everything
```

`tests/statistical/` runs thousands of simulated releases with a known correct answer and
checks the gate's error rates (false SHIP, CI coverage, power, slice false alarms), plus the
CLI exit-code contract. See [tests/statistical/README.md](tests/statistical/README.md).

---

## Publishing to PyPI

Releases are automated via `.github/workflows/publish.yml` using PyPI Trusted Publishing (OIDC, `id-token: write` in the `pypi` GitHub environment):

1. Bump `version` in `pyproject.toml`, commit, and push to `main`.
2. Push a version tag (`git tag v0.2.0 && git push origin v0.2.0`) to run `pytest`, `uv build`, and `pypa/gh-action-pypi-publish@release/v1`.

To verify distributions locally before tagging:

```bash
uv build
uvx twine check dist/*
```
