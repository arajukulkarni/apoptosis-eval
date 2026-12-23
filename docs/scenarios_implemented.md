# Implemented Scenarios Guide

This guide documents all scenarios currently executable end-to-end via `apoptosis.evaluation.runner.evaluate_from_config` and the `apoptosis` CLI.

> **0.2.0 Verdicts, MDE & Power Planning:**
> - **Exit codes:** `0` = `SHIP`, `1` = `DO NOT SHIP`, `2` = usage/config error, `3` = `INCONCLUSIVE`.
> - **MDE & `min_n` warnings:** All comparison results include Minimum Detectable Effect (`mde`, computed at `hyperparameters.power`, default `0.80`) and emit a `min_n` fragility warning whenever `n < min_n` (default `30`).
> - **`INCONCLUSIVE` & `small_slice_policy`:** Non-inferiority safeguards (Scenario 15) and slice checks (Scenario 16) return `INCONCLUSIVE` (exit `3`) when data is insufficient to certify non-inferiority (`mde > margin` or CI straddling `-margin`). Scenario 16 supports `min_slice_n` and `small_slice_policy` (`inconclusive`, `merge_other`, `warn_skip`).
> - **Sample-size planning:** Use `apoptosis plan --power --target-mde 0.05 --n-slices 10 --sd 0.45` (or `--config evaluation_config.yaml` to estimate pilot SD) before running an evaluation.

---

## Scenario 1: Single Human + Champion + Challenger (`2-model-paired`)

- **Topology:** `2-model-paired`
- **Minimum Columns Needed:** Either (`champion_col` + `challenger_col` + 1 `human_annotation_cols` entry) OR (1 `human_annotation_cols` entry containing `"champion"`/`"challenger"`/`"tie"` pairwise preferences with `champion_col`/`challenger_col` omitted).
- **Objective:** Superiority ($p < \alpha$, $\bar{d} > 0$, $\bar{d} \ge \text{min\_mean\_diff}$, $d_z \ge \text{min\_effect\_size}$)
- **Math:**
  For paired items $i = 1, \dots, n$, let $d_i = \text{challenger}_i - \text{champion}_i$ (or $\text{champion}_i - \text{challenger}_i$ when `higher_is_better: false`).
  - Two-sided $(1 - \alpha)$ percentile bootstrap CI on $\bar{d}$
  - Null-shifted bootstrap $p$-value under $H_0: \mu_d = 0$
  - Paired Cohen's $d_z = \bar{d} / s_d$

### `SHIP` / `DO NOT SHIP` Criteria

- **`SHIP`:** All of the following must hold (`decide_superiority_verdict`):
  - `p_value < alpha` (`significant == True`)
  - `mean_diff > 0.0` (where `higher_is_better: false` flips differences to `champion - challenger`)
  - `mean_diff >= min_mean_diff`
  - `cohens_dz >= min_effect_size`
- **`DO NOT SHIP`:** Any of the above fails (`p_value >= alpha`, tie `mean_diff == 0.0`, regression `mean_diff < 0.0`, `mean_diff < min_mean_diff`, or `cohens_dz < min_effect_size`).

### YAML Config (`evaluation_config.yaml`)

```yaml
data:
  source:
    uri: data/sample_eval.csv
  columns:
    champion_col: champion_output
    challenger_col: challenger_output
    human_annotation_cols: [human_annotation]
hyperparameters:
  metric_name: exact_match
  alpha: 0.05
  n_bootstrap: 2000
  seed: 42
```

### CLI Commands

Both `evaluate` and `compare` accept `--short` (key results only) and `--long` (default full output) for both plain text and `--json`, plus `--explain` (configured via `.env` / environment variables `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`) to append a plain-English explanation and print the actual model used:

```bash
# Full output (default / --long)
uv run apoptosis evaluate --config evaluation_config.yaml --long --json
uv run apoptosis compare --input data/sample_eval.csv --config evaluation_config.yaml --long --json

# Key results only (--short) + plain-English explanation (--explain)
uv run apoptosis evaluate --config evaluation_config.yaml --short --explain
uv run apoptosis compare --input data/sample_eval.csv --config evaluation_config.yaml --short --json --explain
```

Example `--short --explain` text output (`evaluate --short --explain`):

```text
Verdict:    SHIP
Scenarios:  [1]
Primary:    SHIP (mean_diff=+0.2000, p=0.0150, dz=0.6500)

Explanation (gpt-4o-mini):
Challenger outperforms Champion with a statistically significant +0.2000 mean improvement (p=0.0150, Cohen's dz=0.6500), so the release gate verdict is SHIP.
```

---

## Scenario 2: Multiple Humans + Champion + Challenger (`2-model-paired`)

- **When It Applies:** You have **2 models** (Champion + Challenger) and `>= 2` human rater columns. (For 1 model without a Champion, use Scenario 4; for 0-model human-only auditing, call `run_human_panel_check()` directly.)
- **Topology:** `2-model-paired`
- **Minimum Columns Needed:** `human_annotation_cols` with `>= 2` rater columns, plus either (`champion_col` + `challenger_col`) OR pairwise preferences (`"champion"`/`"challenger"`/`"tie"`) in the rater columns.
- **Objective:** Panel inter-rater reliability ($\kappa / \alpha \ge \text{min\_rater\_agreement}$) **plus** superiority ($p < \alpha$, $\bar{d} > 0$, $\bar{d} \ge \text{min\_mean\_diff}$, $d_z \ge \text{min\_effect\_size}$) against panel consensus.
- **Math:**
  1. Compute pairwise Cohen's $\kappa$, Fleiss' $\kappa$ (categorical), and Krippendorff's $\alpha$ (nominal for categorical, interval for numeric), plus leave-one-out / mean-$\kappa$ outlier rater detection (`outlier_drop_threshold = 0.15`).
  2. Aggregate per-item panel consensus (plurality vote for categorical, mean for numeric) and score `champion_col` / `challenger_col` against the consensus series.
  3. Run the Scenario 1 paired bootstrap superiority test (plus Scenario 15 safeguards / Scenario 16 slices if configured).

### `SHIP` / `DO NOT SHIP` Criteria

- **`SHIP`:** `primary_agreement_score >= min_rater_agreement` (and not `NaN`) **and** all Scenario 1 superiority conditions pass (plus any configured slices/safeguards). Outlier raters are flagged in `outlier_raters` as a diagnostic warning without blocking `SHIP` when overall panel agreement passes.
- **`DO NOT SHIP`:** `primary_agreement_score < min_rater_agreement` (or `NaN`), or the paired superiority test fails, or any configured slice/safeguard fails.

### YAML Config (`data/sample_multi_human.csv`)

```yaml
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
```

### CLI Commands

```bash
# Full output (default / --long)
uv run apoptosis evaluate --config /tmp/apoptosis_multi_human.yaml --long --json

# Key results only (--short)
uv run apoptosis evaluate --config /tmp/apoptosis_multi_human.yaml --short
```

---

## Scenario 3: Single Human + 1 Model Cold Start (`1-model`)

- **Topology:** `1-model`
- **Minimum Columns Needed:** `challenger_col` (or `champion_col`) + 1 `human_annotation_cols` entry (plus `hyperparameters.target_floor`).
- **Objective:** Target quality floor ($\mu > T$)
- **Math:**
  Compares the single model's per-item scores $x_i$ against the constant quality floor $T$ (`hyperparameters.target_floor`) by testing $d_i = x_i - T$ (or $T - x_i$ when `higher_is_better: false`) with the same paired bootstrap superiority gate.

### `SHIP` / `DO NOT SHIP` Criteria

- **`SHIP`:** Same superiority conditions as Scenario 1 applied to `d_i = score_i - target_floor` (or `target_floor - score_i` if `higher_is_better: false`): `p_value < alpha`, `mean_diff > 0.0`, `mean_diff >= min_mean_diff`, and `cohens_dz >= min_effect_size`.
- **`DO NOT SHIP`:** `target_floor` is not beaten significantly (`p_value >= alpha`), `mean_diff <= 0.0`, `mean_diff < min_mean_diff`, or `cohens_dz < min_effect_size`.

### YAML Config (`data/sample_cold_start.csv`)

```yaml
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
```

### CLI Command

```bash
# Full output (default / --long)
uv run apoptosis evaluate --config /tmp/apoptosis_cold_start.yaml --long --json

# Key results only (--short)
uv run apoptosis evaluate --config /tmp/apoptosis_cold_start.yaml --short
```

---

## Scenario 4: Multiple Humans + 1 Model Cold Start (`1-model`)

- **When It Applies:** You have **1 model** (`challenger_col` or `champion_col`, no Champion needed) and `>= 2` human rater columns evaluated against `target_floor`. (For 2 models, use Scenario 2; for 0-model human-only auditing without models, call `run_human_panel_check()` directly.)
- **Topology:** `1-model`
- **Minimum Columns Needed:** `challenger_col` (or `champion_col`) + `human_annotation_cols` with `>= 2` rater columns (plus `hyperparameters.target_floor`).
- **Objective:** Panel inter-rater reliability ($\kappa / \alpha \ge \text{min\_rater\_agreement}$) **plus** target quality floor ($\mu > T$) against panel consensus.
- **Math:**
  1. Run `run_human_panel_check` on `human_annotation_cols` to compute Fleiss' $\kappa$, Krippendorff's $\alpha$, outlier raters, and per-item consensus.
  2. Score the single model's outputs against `human_panel.consensus` and run the Scenario 3 one-sample bootstrap test against `target_floor` (plus Scenario 15 safeguards / Scenario 16 slices if configured).

### `SHIP` / `DO NOT SHIP` Criteria

- **`SHIP`:** `primary_agreement_score >= min_rater_agreement` (and not `NaN`) **and** all Scenario 3 cold-start superiority conditions pass against `target_floor` (plus any configured slices/safeguards).
- **`DO NOT SHIP`:** `primary_agreement_score < min_rater_agreement` (or `NaN`), or `target_floor` is not beaten significantly, or any configured slice/safeguard fails.

### YAML Config (`data/sample_multi_human.csv`)

```yaml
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
```

### CLI Commands

```bash
# Full output (default / --long)
uv run apoptosis evaluate --config /tmp/apoptosis_multi_human_cold_start.yaml --long --json

# Key results only (--short)
uv run apoptosis evaluate --config /tmp/apoptosis_multi_human_cold_start.yaml --short
```

> **Note (0-Model Human-Only Auditing):** `evaluate_from_config` requires at least one model (`has_champion` or `has_challenger`). To audit a human annotation panel without any model columns (0 models), call `run_human_panel_check()` directly:
>
> ```python
> import pandas as pd
> from apoptosis.checks.human_panel import run_human_panel_check
>
> df = pd.read_csv("data/sample_multi_human.csv")
> report = run_human_panel_check(df[["human_1", "human_2", "human_3"]], min_rater_agreement=0.4)
> print(report.verdict, report.primary_agreement_metric, report.primary_agreement_score, report.outlier_raters)
> ```

---

## Scenario 14: Deterministic Rules / Assertions

- **Topology:** `1-model` or `2-model-paired`
- **Minimum Columns Needed:** `rule_cols` (at least 1 column) + `challenger_col` (or `champion_col` + `challenger_col`); if model columns are non-numeric strings, `human_annotation_cols` is also required.
- **Grader:** `deterministic-rules`
- **Scope & Upstream Contract:** Deterministic assertions (JSON schema validation, SQL execution, regex, citation checks, etc.) are executed upstream before `apoptosis`. `apoptosis` trusts the resulting `0`/`1` pass-fail scores (`rule_cols`) or exact-match strings (`exact-match`) as-is and applies the statistical release gate (e.g., `data/sample_rules.json`).

### `SHIP` / `DO NOT SHIP` Criteria

- **`SHIP` / `DO NOT SHIP`:** Converts exact-match or numeric rule pass-rate columns into per-item scores and applies the Scenario 1 (`2-model-paired`) or Scenario 3 (`1-model`) `SHIP` / `DO NOT SHIP` superiority criteria.

### CLI Command

```bash
# Full output (default / --long)
uv run apoptosis compare --input data/sample_rules.json --mode exact-match --config evaluation_config.yaml --long --json

# Key results only (--short)
uv run apoptosis compare --input data/sample_rules.json --mode exact-match --config evaluation_config.yaml --short
```

---

## Scenario 15: Multi-Dimensional Non-Inferiority Safeguards ($-\Delta$)

- **Topology:** Any (`1-model` or `2-model-paired`)
- **Minimum Columns Needed:** Primary scenario columns (e.g., Scenario 1 or 3) + `safeguards` (at least 1 item with `name`, `champion_col`, `challenger_col`).
- **Objective:** Primary metric superiority **plus** secondary safeguard non-inferiority ($\text{CI}_{\text{lower}} > -\Delta$).
- **Math:**
  For each configured safeguard metric $k$ with margin $\Delta_k \ge 0$:
  1. Compute paired differences $d_i^{(k)}$ respecting `higher_is_better` (when `higher_is_better: false`, e.g. hallucination rate or latency, $d_i^{(k)} = \text{champion}_i^{(k)} - \text{challenger}_i^{(k)}$ so positive $d_i$ always means improvement).
  2. Compute the two-sided $(1 - \alpha)$ bootstrap confidence interval $[\text{CI}_{\text{lower}}, \text{CI}_{\text{upper}}]$ via `compute_paired_bootstrap_stats`.
  3. **Verdict rule:** `SHIP` iff $\text{CI}_{\text{lower}} > -\Delta_k$; otherwise `DO NOT SHIP`.
  4. If **any** safeguard fails non-inferiority, the overall `EvaluationReport.verdict` becomes `DO NOT SHIP` even if the primary metric passed superiority.

### `SHIP` / `DO NOT SHIP` Criteria

- **`SHIP`:** **All** configured safeguards satisfy `ci_lower > -margin` (using each safeguard's `margin` or fallback `hyperparameters.non_inferiority_margin`, and flipping direction to `champion - challenger` when `higher_is_better: false`), in addition to the primary metric passing.
- **`DO NOT SHIP`:** **Any** safeguard has `ci_lower <= -margin` (even if the primary metric passed).

### YAML Config (`data/sample_safeguards.csv`)

```yaml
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
  non_inferiority_margin: 0.05
  alpha: 0.05
  n_bootstrap: 300
  seed: 42
```

### CLI Command

```bash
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
  non_inferiority_margin: 0.05
  alpha: 0.05
  n_bootstrap: 300
  seed: 42
EOF
# Full output (default / --long)
uv run apoptosis evaluate --config /tmp/apoptosis_safeguards.yaml --long --json

# Key results only (--short) + optional plain-English explanation (--explain)
uv run apoptosis evaluate --config /tmp/apoptosis_safeguards.yaml --short
uv run apoptosis evaluate --config /tmp/apoptosis_safeguards.yaml --short --explain
uv run apoptosis evaluate --config /tmp/apoptosis_safeguards.yaml --short --json --explain

.venv/bin/pytest tests/test_non_inferiority.py tests/adversarial/test_adversarial_non_inferiority.py
```

---

## Scenario 16: Multi-Slice / Subgroup Evaluation (Holm-Bonferroni)

- **Topology:** Any (`1-model` or `2-model-paired`) with `slice_col`
- **Minimum Columns Needed:** Primary scenario columns (e.g., Scenario 1, 3, or 14) + `slice_col` (with at least 1 slice having `>= 2` rows).
- **Objective:** Catch subgroup cannibalization hidden by aggregate averages.
- **Math:**
  1. Run paired bootstrap tests independently on each slice $s \in \{1, \dots, m\}$ (requiring $\ge 2$ observations per slice) to obtain raw $p$-values $p_1, \dots, p_m$.
  2. Apply **Holm-Bonferroni** step-down FWER adjustment at level $\alpha$.
  3. A slice is flagged as regressed iff its adjusted $p$-value rejects $H_0$ **and** $\bar{d}_s < 0$. Any regressed slice forces `DO NOT SHIP`.

### `SHIP` / `DO NOT SHIP` Criteria

- **`SHIP`:** **No** slice (with $\ge 2$ paired observations) has a statistically significant regression after Holm-Bonferroni step-down adjustment at `alpha`, and the overall metric passes.
- **`DO NOT SHIP`:** **Any** slice has both Holm-Bonferroni rejection (`raw_p <= alpha / (m - rank + 1)`) **and** `mean_diff < 0.0` (even if the overall aggregate metric passed).

### YAML Config (`data/sample_latency_slices.csv`)

```yaml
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
```

### CLI Command

```bash
# Full output (default / --long)
uv run apoptosis evaluate --config /tmp/apoptosis_latency_slices.yaml --long --json

# Key results only (--short)
uv run apoptosis evaluate --config /tmp/apoptosis_latency_slices.yaml --short
```

---

## Scenario 19: Unpaired / Shadow Traffic Comparison

- **Topology:** `2-model-unpaired` (`paired_items: false`)
- **Minimum Columns Needed:** `champion_col`, `challenger_col` (optional `human_annotation_cols` when outputs are non-numeric). Per-column `NaN`s are dropped independently so `n_champion != n_challenger` is supported.
- **Objective:** Compare Champion vs. Challenger evaluated on independent / shadow-traffic samples.
- **Math:**
  1. Compute directional `mean_diff = mean(chal) - mean(champ)` (negated when `higher_is_better: false`).
  2. Compute unpaired standard error $\sqrt{s_{\text{champ}}^2 / n_{\text{champ}} + s_{\text{chal}}^2 / n_{\text{chal}}}$ and pooled Cohen's $d$.
  3. Compute independent two-sample bootstrap percentile CI at $(1 - \alpha)$ and two-sided permutation $p$-value $(1 + \text{exceed}) / (n_{\text{bootstrap}} + 1)$.

### `SHIP` / `DO NOT SHIP` Criteria

- **`SHIP`:** `p_value < alpha`, `mean_diff > 0`, `mean_diff >= min_mean_diff`, and `cohens_d >= min_effect_size`.
- **`DO NOT SHIP`:** Any of the above fails (or any configured Scenario 15 safeguard fails).

### YAML Config (`data/sample_unpaired.csv`)

```yaml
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
```

### CLI Command

```bash
uv run apoptosis evaluate --config /tmp/apoptosis_unpaired.yaml --short
uv run apoptosis evaluate --config /tmp/apoptosis_unpaired.yaml --long --json
```

---

## Choosing `n_bootstrap`

- **`2000` (default):** Gives a minimum resolvable $p$-value of $\approx 0.0005$ ($1 / 2000$), which is sufficient for standard $\alpha = 0.05$ release gates and fast to run.
- **`5000–10000`:** Use when $p$ is borderline near $\alpha$ (to tighten Monte Carlo variance on the $p$-value and percentile CI bounds) or when evaluating `100+` subgroups in Scenario 16 under Holm-Bonferroni (where the strictest threshold $\alpha / m$ reaches $0.05 / 100 = 0.0005$ and needs finer resolution).
- **`500000`:** Rarely needed—bootstrap Monte Carlo error shrinks only as $1 / \sqrt{n_{\text{bootstrap}}}$—and is memory-heavy on large paired tables because vectorized resampling materializes $O(n_{\text{bootstrap}} \times n)$ arrays in memory.
