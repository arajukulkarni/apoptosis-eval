# Inferential Statistics Knowledge Base for `apoptosis`

This document defines **all variables**, presents a **single end-to-end working example**, and explains every inferential statistics concept used in `apoptosis` (`src/apoptosis/stats/`, `src/apoptosis/judge/`, and `tutorial/01`–`03`) directly against that working example.

---

## 0. Variables & Notation Glossary

Every symbol used in this document and in `apoptosis.stats` / `apoptosis.judge` is defined below:

| Variable / Symbol | Name | Meaning & Role in `apoptosis` | Type / Domain |
|---|---|---|---|
| $n$ | Sample size | Number of paired observations (e.g., SKU-days or prompts) in a test or slice | Integer, $n \ge 1$ |
| $i$ | Observation index | Index of a single paired evaluation unit ($i \in \{1, \dots, n\}$) | Integer |
| $x_{\text{champ}, i}$ | Champion metric | Observed metric value for the production Champion on item $i$ | Float |
| $x_{\text{chal}, i}$ | Challenger metric | Observed metric value for the candidate Challenger on item $i$ | Float |
| $d_i$ | Paired difference | $x_{\text{chal}, i} - x_{\text{champ}, i}$ (negated if lower is better, e.g., latency) | Float |
| $\bar{d}$ | Mean paired difference | Sample average $\frac{1}{n}\sum_{i=1}^n d_i$ | Float |
| $\mu_d$ | True population mean difference | Unknown true expected difference $\mathbb{E}[d_i]$ tested under $H_0$ | Float |
| $s_d$ | Sample standard deviation of $d$ | $\sqrt{\frac{1}{n-1}\sum_{i=1}^n (d_i - \bar{d})^2}$ | Float, $s_d \ge 0$ |
| $B$ | Bootstrap resamples | Number of random resamples with replacement (e.g., $B = 2{,}000$–$10{,}000$) | Integer |
| $b$ | Bootstrap iteration index | Index $b \in \{1, \dots, B\}$ | Integer |
| $\bar{d}^{*(b)}$ | Bootstrap resample mean | Mean of $n$ items sampled with replacement from $d$ on iteration $b$ | Float |
| $\tilde{d}_i$ | Null-shifted difference | $d_i - \bar{d}$, centered so $H_0: \mu_d = 0$ holds during $p$-value resampling | Float |
| $\alpha$ | Significance level | Maximum tolerated false-positive probability (Type I error), typically $0.05$ | Float $\in (0, 1)$ |
| $Q_q(\cdot)$ | Empirical quantile | The $q$-th quantile of bootstrap means (e.g., $Q_{0.025}$, $Q_{0.975}$ for 95% CI) | Float |
| $p$ | Raw $p$-value | Probability of observing $|\bar{\tilde{d}}^*| \ge |\bar{d}|$ under $H_0$ | Float $\in (0, 1]$ |
| $d_z$ | Cohen's $d_z$ | Paired standardized effect size $\bar{d} / s_d$ | Float |
| $d_{\min}$ / $\text{MDE}$ | Minimum detectable / meaningful effect | Smallest practical effect size required to justify shipping | Float $> 0$ |
| $m$ | Number of slices / hypotheses | Count of subgroups (e.g., SKUs, cohorts) tested simultaneously | Integer $\ge 1$ |
| $k$ | Sorted rank index | Position of a slice's $p$-value after sorting ascending ($1 \le k \le m$) | Integer |
| $p_{(k)}$ | $k$-th smallest $p$-value | Ordered raw $p$-value: $p_{(1)} \le p_{(2)} \le \dots \le p_{(m)}$ | Float |
| $\tilde{p}_{(k)}$ | Holm-adjusted $p$-value | Step-down FWER-adjusted $p$-value for rank $k$ | Float $\in [0, 1]$ |
| $\Delta$ | Non-inferiority margin | Maximum acceptable quality drop for a faster/cheaper Challenger | Float $> 0$ |
| $p_o, p_e, \kappa$ | Observed/expected agreement & Cohen's Kappa | Inter-rater agreement metrics for LLM judge vs. golden human labels | Float ($p_o, p_e \in [0,1]$, $\kappa \le 1$) |
| $D_i, S_i, Y_i, \delta_i$ | True demand, stock, POS sales, uncensored indicator | $Y_i = \min(D_i, S_i)$ and $\delta_i = \mathbb{I}(D_i \le S_i)$ | $D_i, S_i, Y_i \ge 0$; $\delta_i \in \{0, 1\}$ |

---

## 1. Running Working Example (Multi-Segment Release Gate)

Throughout Sections 2–7, we use one concrete dataset: evaluating a **Challenger** forecaster against the production **Champion** across **$m = 3$ segments** over **$5$ days each** ($n_{\text{slice}} = 5$, total $n = 15$ segment-day pairs).

The metric $x$ is **Daily Net Margin (€)** (higher is better).

| Slice (`segment`) | Day | $x_{\text{champ}, i}$ (€) | $x_{\text{chal}, i}$ (€) | Paired diff $d_i = x_{\text{chal}, i} - x_{\text{champ}, i}$ (€) |
|---|---:|---:|---:|---:|
| **segment_a** | 1 | 100 | 106 | $+6$ |
| **segment_a** | 2 | 102 | 107 | $+5$ |
| **segment_a** | 3 | 98 | 102 | $+4$ |
| **segment_a** | 4 | 101 | 106 | $+5$ |
| **segment_a** | 5 | 99 | 104 | $+5$ |
| **segment_b** | 1 | 80 | 82 | $+2$ |
| **segment_b** | 2 | 82 | 81 | $-1$ |
| **segment_b** | 3 | 79 | 80 | $+1$ |
| **segment_b** | 4 | 81 | 81 | $0$ |
| **segment_b** | 5 | 78 | 79 | $+1$ |
| **segment_c** | 1 | 60 | 54 | $-6$ |
| **segment_c** | 2 | 62 | 57 | $-5$ |
| **segment_c** | 3 | 58 | 52 | $-6$ |
| **segment_c** | 4 | 61 | 56 | $-5$ |
| **segment_c** | 5 | 59 | 54 | $-5$ |

Let's see how each statistical component of `apoptosis` processes this exact table.

---

## 2. Paired Experimental Design

### Theory
Both Champion and Challenger are evaluated on the exact same $n$ items. By taking $d_i = x_{\text{chal}, i} - x_{\text{champ}, i}$, day-to-day traffic swings cancel out:
$$\text{Var}(\bar{X}_{\text{chal}} - \bar{X}_{\text{champ}}) = \text{Var}(\bar{X}_{\text{chal}}) + \text{Var}(\bar{X}_{\text{champ}}) - 2\,\text{Cov}(\bar{X}_{\text{chal}}, \bar{X}_{\text{champ}})$$

### Walkthrough on the Working Example
Look at **segment_a**: Champion varies between `98` and `102` (€), and Challenger varies between `102` and `107` (€). Because both models see the same daily demand fluctuations, the paired difference $d_i = [6, 5, 4, 5, 5]$ has very tight spread ($s_d = 0.7071$) compared to the raw daily margins.
- **segment_a** ($n_1 = 5$): $\bar{d}_1 = \frac{6+5+4+5+5}{5} = +5.00\text{ €}$
- **segment_b** ($n_2 = 5$): $\bar{d}_2 = \frac{2-1+1+0+1}{5} = +0.60\text{ €}$
- **segment_c** ($n_3 = 5$): $\bar{d}_3 = \frac{-6-5-6-5-5}{5} = -5.40\text{ €}$
- **Overall** ($n = 15$): $\bar{d}_{\text{all}} = \frac{25 + 3 - 27}{15} = \frac{1}{15} \approx +0.0667\text{ €}$

---

## 3. Paired Bootstrapping & Confidence Intervals

### Theory
Because margin and win-rate differences are often skewed or non-Gaussian, `apoptosis` uses non-parametric paired bootstrapping ($B = 2{,}000$, fixed seed for determinism):
1. **Confidence Interval:** Sample $n$ indices with replacement $B$ times, compute $\bar{d}^{*(b)}$, and take $[Q_{\alpha/2}(\bar{d}^*), Q_{1-\alpha/2}(\bar{d}^*)]$.
2. **Null-Shifted $p$-value:** Center the data under $H_0: \mu_d = 0$ via $\tilde{d}_i = d_i - \bar{d}$, resample $\tilde{d}^{*(b)}$ using the same indices, and compute:
   $$p = \frac{1 + \sum_{b=1}^B \mathbb{I}\left(|\bar{\tilde{d}}^{*(b)}| \ge |\bar{d}|\right)}{B + 1}$$
   The $+1$ smoothing guarantees $p \ge \frac{1}{B+1} > 0$, preventing impossible $p = 0.0$ values.

### Walkthrough on the Working Example ($B = 2{,}000$, $\alpha = 0.05$, seed `42`)
- **segment_a:** $\bar{d}_1 = +5.00$, 95% CI $= [+4.40, +5.60]$. Under $\tilde{d}_i = [1, 0, -1, 0, 0]$, no bootstrap mean ever reaches $|5.00|$, so $p = \frac{1 + 0}{2001} \approx 0.0005$.
- **segment_b:** $\bar{d}_2 = +0.60$, 95% CI $= [-0.40, +1.40]$ (crosses $0$!), $p = 0.2359$.
- **segment_c:** $\bar{d}_3 = -5.40$, 95% CI $= [-5.80, -5.00]$, $p = \frac{1 + 0}{2001} \approx 0.0005$.
- **Overall ($n = 15$):** $\bar{d}_{\text{all}} = +0.0667$, 95% CI $= [-2.0667, +2.2000]$, $p = 0.9510$.

### Adversarial Edge Cases
- **Zero variance (`std(d) == 0`):** If all $d_i = 0$, CI is $[0, 0]$ and $p = 1.0$. If all $d_i = c \ne 0$, CI is $[c, c]$ and $p = \frac{1}{B+1}$.
- **Determinism:** Seed `np.random.Generator` from a SHA-256 / xxHash of the input payload—never mutate global `np.random.seed()`.

---

## 4. Effect Size: Cohen's $d_z$

### Theory
A tiny $p$-value tells you an effect is unlikely to be zero; **Cohen's $d_z$** tells you how large the paired shift is relative to its day-to-day noise:
$$d_z = \frac{\bar{d}}{s_d}, \quad s_d = \sqrt{\frac{1}{n - 1} \sum_{i=1}^n (d_i - \bar{d})^2}$$

### Walkthrough on the Working Example
- **segment_a:** $s_{d,1} = \sqrt{\frac{1^2+0^2+(-1)^2+0^2+0^2}{4}} = 0.7071 \implies d_{z,1} = \frac{5.00}{0.7071} = +7.0711$ (massive positive effect).
- **segment_b:** $s_{d,2} = 1.1402 \implies d_{z,2} = \frac{0.60}{1.1402} = +0.5262$ (medium noise-relative effect, not statistically significant at $n=5$).
- **segment_c:** $s_{d,3} = 0.5477 \implies d_{z,3} = \frac{-5.40}{0.5477} = -9.8590$ (massive negative effect).
- **Overall:** $s_{d,\text{all}} = 4.4796 \implies d_{z,\text{all}} = \frac{0.0667}{4.4796} = +0.0149$ (near zero).

### Adversarial Edge Cases
- $n < 2$: $s_d$ is undefined ($n-1=0$); return `0.0` or flag `insufficient_samples`.
- $s_d = 0$: If $\bar{d} = 0$, return `0.0` (not `NaN`). If $\bar{d} \ne 0$, handle explicitly rather than emitting a division-by-zero warning.

---

## 5. Multiple Hypothesis Testing & Holm-Bonferroni

### Theory
If we test $m$ slices at $\alpha = 0.05$, the Family-Wise Error Rate (chance of at least one false positive) inflates to $1 - (1 - \alpha)^m$ (for $m = 120$ SKUs, $\approx 99.8\%$).
**Holm-Bonferroni** controls $\text{FWER} \le \alpha$ without assuming slice independence:
1. Sort raw $p$-values ascending: $p_{(1)} \le p_{(2)} \le \dots \le p_{(m)}$.
2. At rank $k$, compare $p_{(k)}$ against threshold $\frac{\alpha}{m - k + 1}$.
3. Compute monotonic adjusted $p$-values:
   $$\tilde{p}_{(k)} = \max_{j \le k} \min\left(1.0,\; (m - j + 1)\, p_{(j)}\right)$$

### Walkthrough on the Working Example ($m = 3$, $\alpha = 0.05$)
Sort our 3 slice $p$-values:

| Rank $k$ | Slice | Raw $p_{(k)}$ | Holm Threshold $\frac{0.05}{3 - k + 1}$ | Multiplier $(3 - k + 1)$ | Adjusted $\tilde{p}_{(k)}$ | Decision |
|---:|---|---:|---:|---:|---:|---|
| $1$ | **segment_a** | $0.0005$ | $0.0167$ | $3$ | $\min(1, 3 \times 0.0005) = 0.0015$ | Reject $H_0$ (**Win**) |
| $2$ | **segment_c** | $0.0005$ | $0.0250$ | $2$ | $\max(0.0015, 2 \times 0.0005) = 0.0015$ | Reject $H_0$ (**Regression!**) |
| $3$ | **segment_b** | $0.2359$ | $0.0500$ | $1$ | $\max(0.0015, 1 \times 0.2359) = 0.2359$ | Fail to reject $H_0$ |

Notice how monotonicity ($\max_{j \le k}$) keeps `segment_c` at $\tilde{p} = 0.0015$ rather than dropping below `segment_a` to `0.0010`.

### Adversarial Edge Cases
- $m = 0$ or $m = 1$; $p = 0.0$ or $p = 1.0$ across $100+$ slices; ties in $p_{(k)}$; `NaN` $p$-values (must error before sorting).

---

## 6. Segment Cannibalization & Simpson's Paradox

Look at the **Overall** result vs. the **Holm-Bonferroni Slice** results in our working example:
- **Naive Overall Gate:** $\bar{d}_{\text{all}} = +0.0667\text{ €}$, $p = 0.9510$. A naive team might think *"net margin is flat/slightly up, let's ship!"*
- **`apoptosis` Slice Gate:** Holm-Bonferroni catches **segment_c** with $\bar{d}_3 = -5.40\text{ €}$, $d_z = -9.86$, $\tilde{p} = 0.0015 < 0.05$. Even though `segment_a` gained $+5.00\text{ €}$, the Challenger is silently cannibalizing `segment_c`. **Verdict: `DO NOT SHIP`.**

---

## 7. Non-Inferiority Testing (TOST)

### Theory
When a Challenger is **4-bit quantized** (`tutorial/05_quantization_serving`) to cut p95 latency in half, we don't need quality to be *higher*—we need to prove it is **not worse** than the Champion by more than an acceptable margin $\Delta > 0$:
$$H_0: \mu_d \le -\Delta \quad \text{vs.} \quad H_1: \mu_d > -\Delta$$
Reject $H_0$ (pass non-inferiority) if the **lower bound of the $(1 - 2\alpha)$ bootstrap CI** (one-sided $1 - \alpha$ bound) is strictly greater than $-\Delta$.

### Walkthrough on a Slice
Suppose for **segment_b** we allow a margin $\Delta = 1.00\text{ €}$ (so $-\Delta = -1.00\text{ €}$), and our 95% CI lower bound is $-0.40\text{ €}$.
Since $-0.40 > -1.00$, we **reject $H_0$** and declare the Challenger non-inferior on `segment_b`. By contrast, on **segment_c** the CI lower bound is $-5.80 < -1.00$, so it **fails** non-inferiority.

---

## 8. Inter-Rater Agreement (Cohen's $\kappa$, Fleiss' $\kappa$, Krippendorff's $\alpha$) & Position-Swap Bias

### Theory
For LLM-as-a-Judge (`apoptosis.judge`) and multi-human annotation (`apoptosis.stats.agreement`), we measure inter-rater agreement beyond chance:

1. **Cohen's $\kappa$ (2 raters, pairwise):**
   $$\kappa = \frac{p_o - p_e}{1 - p_e}, \quad p_e = \sum_{c} p_{A, c} \cdot p_{B, c}$$
   We also run every LLM judge pair in both orders `(A, B)` and `(B, A)` to detect position bias.

2. **Fleiss' $\kappa$ ($m \ge 2$ raters, categorical/discrete ratings):**
   Across $N$ items with $n_i \ge 2$ valid ratings per item (total valid ratings $T = \sum_{i=1}^N n_i$, category counts $c_{i,c}$):
   $$\kappa_{\text{Fleiss}} = \frac{\bar{P} - P_e}{1 - P_e}, \quad \bar{P} = \frac{1}{N}\sum_{i=1}^N \frac{\sum_c c_{i,c}(c_{i,c} - 1)}{n_i(n_i - 1)}, \quad P_e = \sum_c \left(\frac{\sum_{i=1}^N c_{i,c}}{T}\right)^2$$

3. **Krippendorff's $\alpha$ ($m \ge 2$ raters, handles missing ratings):**
   Retaining units $u$ with $m_u \ge 2$ valid ratings ($n = \sum_u m_u$ total retained ratings):
   $$\alpha = 1 - \frac{D_o}{D_e}$$
   - **Nominal** (`is_numeric=False`): $D_o = \frac{1}{n}\sum_u \frac{m_u^2 - \sum_c c_{u,c}^2}{m_u - 1}$, $\;D_e = \frac{n^2 - \sum_c c_{\cdot,c}^2}{n(n - 1)}$.
   - **Interval** (`is_numeric=True`, squared-difference): $D_o = \frac{1}{n}\sum_u \frac{2 m_u \sum_{v \in u}(v - \bar{v}_u)^2}{m_u - 1}$, $\;D_e = \frac{2\sum_v (v - \bar{v})^2}{n - 1}$.

### Interpretation Scales

**Landis & Koch Agreement Scale ($\kappa$):**
| $\kappa$ Range | Interpretation |
|---|---|
| $< 0.00$ | Worse than chance |
| $0.00\text{--}0.20$ | Slight |
| $0.21\text{--}0.40$ | Fair |
| $0.41\text{--}0.60$ | Moderate |
| $0.61\text{--}0.80$ | Substantial |
| $0.81\text{--}1.00$ | Almost Perfect |

**Krippendorff's $\alpha$ Thresholds:**
- $\alpha \ge 0.80$: **Reliable** (safe for release-gate decisions)
- $0.67 \le \alpha < 0.80$: **Tentative** (draw tentative conclusions only)
- $\alpha < 0.67$: **Unreliable** (insufficient rater consistency)

### Walkthrough Example ($n = 10$ golden prompts, binary `Win` / `Loss`)
Suppose Rater A vs. Rater B counts are:
- Both `Win`: $6$, Both `Loss`: $3$ $\implies p_o = \frac{6 + 3}{10} = 0.90$
- Rater A `Win` / Rater B `Loss`: $1$, Rater A `Loss` / Rater B `Win`: $0$
- Distinct marginals: Rater A $= 0.70\text{ Win} / 0.30\text{ Loss}$; Rater B $= 0.60\text{ Win} / 0.40\text{ Loss}$.
- Expected chance agreement: $p_e = (0.70 \times 0.60) + (0.30 \times 0.40) = 0.42 + 0.12 = 0.54$.
- **Cohen's $\kappa$:** $\kappa = \frac{0.90 - 0.54}{1 - 0.54} = \frac{0.36}{0.46} \approx 0.783 \implies$ **Substantial agreement** ($0.61\text{--}0.80$).

### Adversarial Edge Cases
- **$p_e = 1.0$ (or $D_e = 0.0$):** All labels are identical (e.g., 100% `Win`). Handle $1 - p_e = 0$ explicitly (returning `1.0` when $p_o \approx 1.0$, else `0.0`) rather than returning `NaN`.
- **100% position bias:** `(A, B) -> A` and `(B, A) -> B` on every prompt $\implies$ all pairs become ties/invalid and the gate halts (`DO NOT SHIP`).

---

## 9. Censored Demand (POS Sales vs. True Demand)

### Theory
In `tutorial/01_censored_demand`, Point-of-Sale data records **sales**, which are right-censored whenever stock runs out:
$$Y_i = \min(D_i, S_i), \quad \delta_i = \mathbb{I}(D_i \le S_i)$$

### Walkthrough Example (5 days of `segment_c`)
| Day $i$ | Stock $S_i$ | True Demand $D_i$ | Observed POS Sales $Y_i$ | Uncensored $\delta_i$ |
|---:|---:|---:|---:|---:|
| 1 | 50 | 45 | 45 | $1$ (no stockout) |
| 2 | 50 | 68 | 50 | $0$ (**censored**) |
| 3 | 50 | 48 | 48 | $1$ (no stockout) |
| 4 | 50 | 72 | 50 | $0$ (**censored**) |
| 5 | 50 | 47 | 47 | $1$ (no stockout) |

- **Raw POS mean:** $\bar{Y} = \frac{45+50+48+50+47}{5} = 48.0$ units/day.
- **True demand mean:** $\bar{D} = \frac{45+68+48+72+47}{5} = 56.0$ units/day.
Evaluating or training on $Y_i$ underestimates true demand by $8.0$ units/day and rewards under-forecasting. **Edge case:** If $\delta_i = 0$ for all $i$ (100% stockouts), the upper tail is unidentifiable without pooling across similar SKUs.

---

## 10. Scenario 3: 1-Model Cold Start vs. `target_floor`

### Theory
When launching a brand-new model with no incumbent Champion (cold start), `run_cold_start_test` evaluates a single model's scores $x_1, \dots, x_n$ against a fixed quality floor $T$ (`target_floor`).
It constructs a synthetic constant Champion baseline $x_{\text{champ}, i} = T$ for all $i \in \{1, \dots, n\}$, reducing the problem to a paired one-sample test:
$$d_i = x_i - T \quad (\text{or } T - x_i \text{ if } \texttt{higher\_is\_better=False})$$
Because $T$ is constant, $s_d = s_x$, $\text{SE} = s_x / \sqrt{n}$, and $d_z = (\bar{x} - T) / s_x$. The standard paired bootstrap CI, null-shifted $p$-value, and superiority verdict (`SHIP` / `DO NOT SHIP` / `INCONCLUSIVE`) then apply directly.

### Worked Example ($n = 5$, `target_floor` $T = 0.80$, $\alpha = 0.05$)
Suppose a cold-start model achieves scores $x = [0.84, 0.88, 0.82, 0.90, 0.86]$:
- **Synthetic baseline:** $[0.80, 0.80, 0.80, 0.80, 0.80]$.
- **Differences:** $d_i = x_i - 0.80 = [+0.04, +0.08, +0.02, +0.10, +0.06]$.
- **Mean difference:** $\bar{d} = \frac{0.04 + 0.08 + 0.02 + 0.10 + 0.06}{5} = +0.06$.
- **Spread & SE:** $s_d = \sqrt{\frac{(-0.02)^2 + 0.02^2 + (-0.04)^2 + 0.04^2 + 0^2}{4}} = \sqrt{0.0010} \approx 0.0316$, $\;\text{SE} = \frac{0.0316}{\sqrt{5}} \approx 0.0141$.
- **Effect size:** $d_z = \frac{0.06}{0.03162} \approx +1.8974$.
- **Null-shifted $p$-value:** $\tilde{d}_i = [-0.02, +0.02, -0.04, +0.04, 0.00]$. Even the most extreme resample mean ($0.04$) is below $|\bar{d}| = 0.06$, so $0$ of $B = 2{,}000$ resamples exceed $0.06 \implies p = \frac{1 + 0}{2001} \approx 0.0005 < 0.05$.
- **Verdict:** 95% CI lies strictly above $0$ and $p < 0.05 \implies$ **`SHIP`** (provided $d_z \ge d_{\min}$).

---

## 11. Scenario 19: Unpaired / Shadow Traffic Comparison

### Theory
In shadow-traffic or independent A/B deployments, Champion ($n_1$ items) and Challenger ($n_2$ items) are evaluated on **different** traffic samples ($n_1$ and $n_2$ need not be equal), so item-level pairing $d_i$ does not exist. `apoptosis.stats.unpaired` computes:
1. **Unpaired Standard Error:**
   $$\text{SE} = \sqrt{\frac{s_1^2}{n_1} + \frac{s_2^2}{n_2}}$$
2. **Pooled Cohen's $d$:**
   $$d = \frac{\bar{x}_2 - \bar{x}_1}{s_{\text{pooled}}}, \quad s_{\text{pooled}} = \sqrt{\frac{(n_1 - 1) s_1^2 + (n_2 - 1) s_2^2}{n_1 + n_2 - 2}}$$
   (negated if `higher_is_better=False`).
3. **Two-Sample Bootstrap CI:** Independently resample $n_1$ items with replacement from Champion and $n_2$ items with replacement from Challenger $B$ times, compute $\Delta^{*(b)} = \bar{x}_2^{*(b)} - \bar{x}_1^{*(b)}$, and take $[Q_{\alpha/2}(\Delta^*), Q_{1-\alpha/2}(\Delta^*)]$.
4. **Permutation $p$-value:** Pool all $n_1 + n_2$ scores under $H_0$ (exchangeability), randomly partition into groups of size $n_1$ and $n_2$, and compute:
   $$p = \frac{1 + \sum_{b=1}^B \mathbb{I}\left(|\Delta_{\text{perm}}^{(b)}| \ge |\bar{x}_2 - \bar{x}_1|\right)}{B + 1}$$

### Worked Example: Champion `[10, 20, 30, 40, 50]` vs. Challenger `[60, 70, 80, 90, 100]`
1. **Group means & variances ($n_1 = n_2 = 5$):**
   - Champion: $\bar{x}_1 = 30.0$, $\;s_1^2 = \frac{(-20)^2 + (-10)^2 + 0^2 + 10^2 + 20^2}{5 - 1} = \frac{1000}{4} = 250.0$.
   - Challenger: $\bar{x}_2 = 80.0$, $\;s_2^2 = \frac{(-20)^2 + (-10)^2 + 0^2 + 10^2 + 20^2}{5 - 1} = \frac{1000}{4} = 250.0$.
   - Observed difference: $\Delta_{\text{obs}} = 80.0 - 30.0 = +50.0$.
2. **Standard Error:**
   $$\text{SE} = \sqrt{\frac{250}{5} + \frac{250}{5}} = \sqrt{50 + 50} = \sqrt{100} = 10.0$$
3. **Pooled Cohen's $d$:**
   $$s_{\text{pooled}} = \sqrt{\frac{4 \times 250 + 4 \times 250}{5 + 5 - 2}} = \sqrt{250} \approx 15.8114 \implies d = \frac{50.0}{\sqrt{250}} = \sqrt{10} \approx 3.1623$$
4. **Permutation $p$-value & Verdict:**
   - There are $\binom{10}{5} = 252$ total ways to partition the $10$ pooled values into two groups of $5$.
   - Because every Challenger score exceeds every Champion score, only $2$ of the $252$ splits (the observed split and its exact mirror) yield $|\Delta_{\text{perm}}| \ge 50.0$ (exact $p = 2 / 252 \approx 0.0079$; Monte Carlo permutation at $B = 2{,}000$ gives $p \approx 0.0100$).
   - Since $p = 0.0100 < \alpha = 0.05$ and $d = 3.1623 > 0 \implies$ **`SHIP`**.

### Why 3v3 Cannot Beat $\alpha = 0.05$
With $n_1 = 3$ and $n_2 = 3$, there are only $\binom{6}{3} = 20$ possible partitions. Even with complete separation between groups, $2$ partitions (observed and mirrored) achieve $|\Delta_{\text{perm}}| \ge |\Delta_{\text{obs}}|$, so the minimum possible two-sided permutation $p$-value is:
$$p_{\min} = \frac{2}{\binom{6}{3}} = \frac{2}{20} = 0.10 > 0.05$$
Thus, a 3v3 unpaired test can **never** reach significance at $\alpha = 0.05$ (at least $4$v$4$ is needed, where $\binom{8}{4} = 70$ and $p_{\min} = 2/70 \approx 0.0286 < 0.05$).

---

## 12. Statistical Power, MDE & Sample-Size Planning

### Theory
Statistical power ($1 - \beta$) is the probability of rejecting $H_0$ when a true effect of magnitude $\Delta$ exists. Under a two-sided normal approximation with $K$ simultaneous tests (e.g., $K$ slices under Holm-Bonferroni step-1 correction), the effective significance level is:
$$\alpha_{\text{eff}} = \frac{\alpha}{K}$$

1. **Minimum Detectable Effect (MDE) from Standard Error $\text{SE}$:**
   $$\text{MDE} = \left(z_{1 - \alpha_{\text{eff}} / 2} + z_{1 - \beta}\right) \cdot \text{SE}$$
   For paired observations of size $n$ with difference standard deviation $s_d$, $\text{SE} = s_d / \sqrt{n}$, so:
   $$\text{MDE}(n, s_d) = \left(z_{1 - \alpha_{\text{eff}} / 2} + z_{1 - \beta}\right) \cdot \frac{s_d}{\sqrt{n}}$$
2. **Achieved Power for Target Effect $\Delta$:**
   $$1 - \beta = 1 - \Phi\!\left(z_{1 - \alpha_{\text{eff}} / 2} - \frac{|\Delta|}{\text{SE}}\right) + \Phi\!\left(-z_{1 - \alpha_{\text{eff}} / 2} - \frac{|\Delta|}{\text{SE}}\right)$$
3. **Required Sample Size per Test ($n \ge 2$) for Target $\text{MDE}$:**
   $$n = \left\lceil \left(\frac{\left(z_{1 - \alpha_{\text{eff}} / 2} + z_{1 - \beta}\right) \cdot s_d}{\text{MDE}_{\text{target}}}\right)^2 \right\rceil$$

### Worked Example ($n = 40$ per slice, $K = 10$ slices, $s_d = 0.45$, $\alpha = 0.05$, $1 - \beta = 0.80$)
Suppose we evaluate $K = 10$ slices simultaneously with $n = 40$ paired items per slice and $s_d = 0.45$:
1. **Effective $\alpha$:** $\alpha_{\text{eff}} = \frac{0.05}{10} = 0.005$.
2. **Critical $z$-scores:** $z_{1 - 0.005/2} = z_{0.9975} \approx 2.8070$, and $z_{0.80} \approx 0.8416$.
3. **Standard Error:** $\text{SE} = \frac{0.45}{\sqrt{40}} \approx 0.07115$.
4. **MDE:**
   $$\text{MDE} = (2.8070 + 0.8416) \times 0.07115 \approx 3.6487 \times 0.07115 \approx 0.2596 \approx 0.25$$
   With $n = 40$ across $10$ slices, the test can only reliably detect drops of $\sim 0.25$ ($25$ percentage points) or larger. Any non-inferiority margin $\Delta = 0.05$ is far smaller than $\text{MDE} \approx 0.25$, so an inconclusive CI yields **`INCONCLUSIVE`** (exit `3`) rather than a false **`SHIP`**.
5. **Required $n$ for $\text{MDE}_{\text{target}} = 0.05$:**
   $$n = \left\lceil \left(\frac{3.6487 \times 0.45}{0.05}\right)^2 \right\rceil = \lceil 32.8379^2 \rceil = 1{,}079 \text{ items per slice } (10{,}790 \text{ total})$$

---

## 13. Engineering & Rust-Readiness Checklist

Per [AGENTS.md](../../AGENTS.md), core functions in `src/apoptosis/stats/` must be:
- **Pure functions:** Typed arrays + explicit `seed` / `rng`; no global state or I/O.
- **Edge-case safe:** Guard `n < 2`, `std == 0`, `NaN`/`Inf`, `p == 0.0`, `p == 1.0`, and `p_e == 1.0`.
- **Adversarially tested (`tests/adversarial/`):** Verify Holm-Bonferroni monotonicity, permutation invariance of paired bootstrap, and `champion == challenger` $\implies \bar{d} = 0, d_z = 0, p = 1.0$.
