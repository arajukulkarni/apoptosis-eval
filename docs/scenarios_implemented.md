# Implemented Scenarios Guide

This guide documents all scenarios currently executable end-to-end via `apoptosis.evaluation.runner.evaluate_from_config` and the `apoptosis` CLI.

---

## Scenario 1: Single Human + Champion + Challenger (`2-model-paired`)

- **Topology:** `2-model-paired`
- **Objective:** Superiority ($p < \alpha$, $\bar{d} > 0$, $\bar{d} \ge \text{min\_mean\_diff}$, $d_z \ge \text{min\_effect\_size}$)
- **Math:**
  For paired items $i = 1, \dots, n$, let $d_i = \text{challenger}_i - \text{champion}_i$ (or $\text{champion}_i - \text{challenger}_i$ when `higher_is_better: false`).
  - Two-sided $(1 - \alpha)$ percentile bootstrap CI on $\bar{d}$
  - Null-shifted bootstrap $p$-value under $H_0: \mu_d = 0$
  - Paired Cohen's $d_z = \bar{d} / s_d$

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

Both `evaluate` and `compare` accept `--short` (key results only) and `--long` (default full output) for both plain text and `--json`:

```bash
# Full output (default / --long)
uv run apoptosis evaluate --config evaluation_config.yaml --long --json
uv run apoptosis compare --input data/sample_eval.csv --config evaluation_config.yaml --long --json

# Key results only (--short)
uv run apoptosis evaluate --config evaluation_config.yaml --short
uv run apoptosis compare --input data/sample_eval.csv --config evaluation_config.yaml --short --json
```

Example `--short` text output (`evaluate --short`):

```text
Verdict:    SHIP
Scenarios:  [1]
Primary:    SHIP (mean_diff=+0.2000, p=0.0150, dz=0.6500)
```

---

## Scenario 3: Single Human + 1 Model Cold Start (`1-model`)

- **Topology:** `1-model`
- **Objective:** Target quality floor ($\mu > T$)
- **Math:**
  Compares the single model's per-item scores $x_i$ against the constant quality floor $T$ (`hyperparameters.target_floor`) by testing $d_i = x_i - T$ with the same paired bootstrap superiority gate.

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

## Scenario 14: Deterministic Rules / Assertions (Partial)

- **Topology:** `1-model` or `2-model-paired`
- **Grader:** `deterministic-rules`
- **Current Scope:** Supports exact-match and numeric rule/pass-rate columns (`rule_cols`, e.g., `data/sample_rules.json`). Full programmatic assertion engines (JSON schema validation, SQL execution, regex/citation checkers) are planned.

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
- **Objective:** Primary metric superiority **plus** secondary safeguard non-inferiority ($\text{CI}_{\text{lower}} > -\Delta$).
- **Math:**
  For each configured safeguard metric $k$ with margin $\Delta_k \ge 0$:
  1. Compute paired differences $d_i^{(k)}$ respecting `higher_is_better` (when `higher_is_better: false`, e.g. hallucination rate or latency, $d_i^{(k)} = \text{champion}_i^{(k)} - \text{challenger}_i^{(k)}$ so positive $d_i$ always means improvement).
  2. Compute the two-sided $(1 - \alpha)$ bootstrap confidence interval $[\text{CI}_{\text{lower}}, \text{CI}_{\text{upper}}]$ via `compute_paired_bootstrap_stats`.
  3. **Verdict rule:** `SHIP` iff $\text{CI}_{\text{lower}} > -\Delta_k$; otherwise `DO NOT SHIP`.
  4. If **any** safeguard fails non-inferiority, the overall `EvaluationReport.verdict` becomes `DO NOT SHIP` even if the primary metric passed superiority.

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

# Key results only (--short)
uv run apoptosis evaluate --config /tmp/apoptosis_safeguards.yaml --short

.venv/bin/pytest tests/test_non_inferiority.py tests/adversarial/test_adversarial_non_inferiority.py
```

---

## Scenario 16: Multi-Slice / Subgroup Evaluation (Holm-Bonferroni)

- **Topology:** Any (`1-model` or `2-model-paired`) with `slice_col`
- **Objective:** Catch subgroup cannibalization hidden by aggregate averages.
- **Math:**
  1. Run paired bootstrap tests independently on each slice $s \in \{1, \dots, m\}$ (requiring $\ge 2$ observations per slice) to obtain raw $p$-values $p_1, \dots, p_m$.
  2. Apply **Holm-Bonferroni** step-down FWER adjustment at level $\alpha$.
  3. A slice is flagged as regressed iff its adjusted $p$-value rejects $H_0$ **and** $\bar{d}_s < 0$. Any regressed slice forces `DO NOT SHIP`.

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
