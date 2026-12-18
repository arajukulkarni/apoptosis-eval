# Knowledge Base: `p`-Value Decision Gate (Preliminary Go / No-Go)

This document captures the full specification, decision logic, examples, CLI usage, and limitations of the preliminary **paired $p$-value decision gate** implemented in `src/apoptosis/stats/comparator.py` and exposed via `apoptosis compare`.

---

## 1. Purpose

Before promoting a **Challenger** model over the production **Champion**, the $p$-value decision gate evaluates both models on the **same inputs** alongside **human annotations** (or numeric scores) and outputs:
- **Standard Error ($\text{SE}$)**
- **Confidence Interval ($\text{CI}$, default 95%)**
- **Two-sided paired bootstrap $p$-value**
- **Cohen's $d_z$ (effect size)**
- **Preliminary Verdict:** `SHIP` (exit code `0`) or `DO NOT SHIP` (exit code `1`), with a human-readable `reason`.

---

## 2. Variables, Metrics, and Configuration

### Output Fields (`ComparisonResult`)
| Field | Formula / Meaning |
|---|---|
| `n` | Number of paired observations ($n \ge 2$) |
| `champion_mean` | Mean score of the Champion model |
| `challenger_mean` | Mean score of the Challenger model |
| `mean_diff` ($\bar{d}$) | Mean paired difference: $\text{Challenger} - \text{Champion}$ (negated if `higher_is_better=False`) |
| `std_diff` ($s_d$) | Sample standard deviation of paired differences (**item-to-item noise**) |
| `standard_error` ($\text{SE}$) | $s_d / \sqrt{n}$ |
| `ci_lower`, `ci_upper` | Percentile bootstrap confidence interval at `1 - alpha` |
| `p_value` | Two-sided null-shifted paired bootstrap $p$-value with $(1 + k)/(B + 1)$ smoothing |
| `cohens_dz` ($d_z$) | $\bar{d} / s_d$ (signal-to-noise ratio; `0.0` if $\bar{d} = s_d = 0$, $\pm\infty$ if $s_d = 0, \bar{d} \ne 0$) |
| `significant` | `True` if `p_value < alpha`, else `False` |
| `verdict` | `SHIP` or `DO NOT SHIP` |

### Gate Thresholds (`ComparisonConfig`)
| Parameter | Default | Role |
|---|---|---|
| `alpha` | `0.05` | Maximum false-positive probability allowed |
| `n_bootstrap` | `2000` | Number of bootstrap resamples ($B$) |
| `min_mean_diff` | `0.0` | Minimum raw improvement required to `SHIP` |
| `min_effect_size` | `0.0` | Minimum Cohen's $d_z$ required to `SHIP` |
| `higher_is_better` | `True` | Set `False` for latency/error metrics (`--lower-is-better`) |
| `seed` | `None` | Explicit RNG seed; if `None`, derived deterministically via SHA-256 |

---

## 3. The 4-Step Decision Gate Logic (`_decide_verdict`)

A two-sided $p < 0.05$ **by itself does NOT mean `SHIP`**—a Challenger that is *significantly worse* than Champion will also produce $p < 0.05$. Therefore, `_decide_verdict` enforces four sequential checks:

1. **Statistical Significance (`p_value < alpha`)**
   - If `p_value >= alpha` $\rightarrow$ **`DO NOT SHIP`** (*"No statistically significant difference"*).
   - Meaning: Under $H_0$ (no true difference), the observed difference is plausible by random chance alone.

2. **Direction Check (`mean_diff > 0.0`)**
   - If `mean_diff <= 0.0` $\rightarrow$ **`DO NOT SHIP`** (*"Challenger regressed vs. Champion"*).
   - Example: Champion = `0.80`, Challenger = `0.50` gives `mean_diff = -0.30` and $p = 0.0005$. Even though $p < 0.05$, Challenger is worse and is rejected.

3. **Minimum Raw Gain (`mean_diff >= min_mean_diff`)**
   - If `mean_diff < min_mean_diff` $\rightarrow$ **`DO NOT SHIP`**.
   - Why: With a very large dataset (e.g., $n = 50{,}000$), a practically meaningless gain like `0.8000` $\rightarrow$ `0.8002` (`mean_diff = +0.0002`) can still yield $p = 0.001$. Setting `min_mean_diff = 0.01` blocks trivial gains.

4. **Signal-to-Noise / Item-to-Item Noise Check (`cohens_dz >= min_effect_size`)**
   - If `cohens_dz < min_effect_size` $\rightarrow$ **`DO NOT SHIP`**.
   - **What is item-to-item noise ($s_d$)?** It is how much $d_i$ jumps up and down from one test item (prompt, customer, or day) to the next.
   - **Example:** Two Challengers both have `mean_diff = +2.0`:
     - *Consistent Challenger:* diffs `[+2.1, +1.9, +2.0, +2.0]` $\rightarrow$ $s_d = 0.08$, $d_z = 25.0$ (steady gain).
     - *Erratic Challenger:* diffs `[+20, -18, +22, -16]` $\rightarrow$ $s_d = 21.8$, $d_z = 0.09$ (wildly inconsistent).
   - Setting `min_effect_size = 0.2` (or `0.5`) rejects erratic Challengers whose average gain is drowned out by volatility.

Only when **all four** checks pass does the gate return **`SHIP`**.

---

## 4. Scoring Modes (`apoptosis compare`)

| Mode | Input Columns Expected | How Scores Are Computed |
|---|---|---|
| `exact-match` | `champion_output`, `challenger_output`, `human_annotation` | `1.0` if output matches `human_annotation`, else `0.0` (custom `scorer` supported in Python SDK) |
| `scores` | `champion_output`, `challenger_output` (numeric) | Compared directly as paired floats |
| `pairwise` | `human_annotation` (`"challenger"`, `"champion"`, `"tie"`) | Mapped to `(0, 1)`, `(1, 0)`, `(0.5, 0.5)` |
| `auto` (default) | Any of the above | Automatically selects `scores`, `exact-match`, or `pairwise` |

---

## 5. Runnable CLI Examples (Using `data/`)

```bash
# 1. Exact-match vs. human_annotation -> SHIP (exit 0)
uv run apoptosis compare --input data/sample_eval.csv

# 2. Numeric Champion vs. Challenger margins -> DO NOT SHIP (exit 1)
uv run apoptosis compare --input data/sample_scores.csv --mode scores

# 3. Pairwise human preferences as JSON -> SHIP (exit 0)
uv run apoptosis compare --input data/sample_prefs.jsonl --mode pairwise --json
```

Observed results on the included sample files:
- `data/sample_eval.csv`: `SHIP` (`n=12`, `mean_diff=+0.7500`, `SE=0.130558`, `95% CI=[0.5000, 1.0000]`, `p=0.000500`, `dz=1.658312`)
- `data/sample_scores.csv`: `DO NOT SHIP` (`n=15`, `mean_diff=+0.0667`, `SE=1.156623`, `95% CI=[-2.2017, 2.2000]`, `p=0.959520`, `dz=0.014882`)

---

## 6. Limits of the Preliminary $p$-Value Decision Gate

This gate is a **preliminary** checkpoint. On its own, it has six important limitations that later `apoptosis` modules address:

1. **Hides slice regressions (Simpson's Paradox):** An overall flat or positive average can mask a severe regression on a critical subgroup (e.g., `segment_c` in `data/sample_scores.csv`). *Addressed by:* per-slice testing + **Holm-Bonferroni** correction.
2. **Assumes independent rows:** Paired bootstrapping assumes rows are i.i.d. Autocorrelated days or multi-turn prompts from the same session underestimate $\text{SE}$ and inflate false positives.
3. **Low power / narrow CIs at small $n$:** With $n < 10$–$15$, genuine improvements may fail to reach $p < 0.05$, and percentile CIs can be slightly narrow.
4. **Ignores asymmetric business cost:** `mean_diff` weights every unit equally, whereas in production (e.g., Newsvendor perishable waste vs. stockout churn), one error type can cost 5–10× more than another.
5. **Ignores operational SLAs:** A model can pass quality ($p < 0.05$, $d_z > 0.5$) and still violate p95 latency, throughput, or token-cost budgets.
6. **Exact-match blindness:** Without a custom `scorer` or calibrated LLM judge, string exact-match penalizes semantically identical outputs (e.g., `"10"` vs. `"10 loaves"`).
