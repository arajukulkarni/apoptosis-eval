# `apoptosis` Capability Matrix & Architecture (20 Scenarios)

Instead of implementing 20 separate, duplicated pipelines, `apoptosis` composes **orthogonal capabilities** along four axes:
1. **Evaluation Topology:** `1-model` (cold start) | `2-model-paired` | `2-model-unpaired` (shadow) | `label-free-drift`
2. **Grader / Oracle:** `single-human` | `multi-human` | `llm-judge` | `llm-jury` | `deterministic-rules` | `ground-truth-numeric` | `ground-truth-censored` | `ground-truth-classification` | `agent-trajectory`
3. **Gate Objective:** `superiority` ($p < \alpha, \bar{d} > 0$) | `target-floor` ($\mu > T$) | `non-inferiority` ($\text{CI}_{\text{lower}} > -\Delta$) | `pareto-sla`
4. **Cross-Cutting Modifiers:** `multi-slice` (Holm-Bonferroni) | `multi-dimensional` (primary + safeguard tolerances)

---

## Scenario-to-Capability Mapping

| # | Scenario | Topology | Grader / Oracle | Statistical & Gate Methods | Status |
|---:|---|---|---|---|---|
| 1 | Single Human + Champion + Challenger | `2-model-paired` | `single-human` | Paired bootstrap CI, $p$-value, SE, Cohen's $d_z$ | **Implemented** (`apoptosis compare`) |
| 2 | Multiple Humans + Champion + Challenger | `2-model-paired` | `multi-human` | Cohen's $\kappa$, Fleiss' $\kappa$, Krippendorff's $\alpha$, outlier rater flag, consensus + paired test | Planned |
| 3 | Single Human + 1 Model (Cold Start) | `1-model` | `single-human` | One-sample bootstrap CI & $p$-value vs. quality floor $T$ | Planned |
| 4 | Multiple Humans + 1 Model (Cold Start) | `1-model` | `multi-human` | Inter-rater reliability + consensus vs. floor $T$ (model vs. rubric diagnosis) | Planned |
| 5 | LLM-as-a-Judge + Champion + Challenger | `2-model-paired` | `llm-judge` | Position swapping `(A,B)` / `(B,A)`, position-bias rate, paired win/tie/loss test | Planned |
| 6 | LLM-as-a-Judge + 1 Model (Cold Start) | `1-model` | `llm-judge` | Rubric scoring + one-sample test vs. floor $T$ | Planned |
| 7 | LLM Judge + Single Human + Champion + Challenger | `2-model-paired` | `llm-judge` + `single-human` | Judge calibration (Cohen's $\kappa$ on golden set) before scaled paired test | Planned |
| 8 | LLM Judge + Multiple Humans + Champion + Challenger | `2-model-paired` | `llm-judge` + `multi-human` | Judge-vs-panel agreement benchmarked against human-to-human ceiling | Planned |
| 9 | LLM Judge + Multiple Humans + 1 Model | `1-model` | `llm-judge` + `multi-human` | Standalone rubric judge validation vs. panel consensus & disagreement patterns | Planned |
| 10 | Multi-Judge Ensemble (LLM Jury) + Champion + Challenger | `2-model-paired` | `llm-jury` | Inter-judge agreement + aggregated jury win rates | Planned |
| 11 | Actual Outcome vs. Forecast (Champion + Challenger) | `2-model-paired` | `ground-truth-numeric` | Asymmetric business cost (e.g., Newsvendor waste vs. stockout) + paired test | Planned |
| 12 | Actual Outcome Subject to Stockout vs. Forecast | `2-model-paired` | `ground-truth-censored` | Right-censored evaluation / Tobit or survival uncensoring before paired test | Planned |
| 13 | Actual Labels vs. Classification / Ranking | `2-model-paired` | `ground-truth-classification` | Threshold FP/FN dollar cost + calibration checks (ECE/Brier) + paired test | Planned |
| 14 | Deterministic Rules / Assertions + 1 or 2 Models | `1-model` / `2-model-paired` | `deterministic-rules` | Programmatic checks (JSON schema, SQL exec, regex, citations) + pass-rate gate | Partial (`exact-match` done) |
| 15 | Multi-Dimensional / Non-Inferiority Eval | Any | Any | Primary improvement test + secondary safeguard non-inferiority ($-\Delta$) | **Implemented** (`apoptosis evaluate`) |
| 16 | Multi-Slice / Subgroup Evaluation | Any | Any | Per-slice tests + Holm-Bonferroni FWER correction (catches cannibalization) | Planned |
| 17 | Quality vs. Efficiency (Pareto Eval) | `2-model-paired` | Any + SLA | Non-inferior quality within $-\Delta$ + p95 latency / token / cost reduction | Planned |
| 18 | Agentic / Multi-Step Trajectory Eval | `1-model` / `2-model-paired` | `agent-trajectory` | Final outcome + intermediate step accuracy, tool-call efficiency, error recovery | Planned |
| 19 | Unpaired / Shadow Traffic Comparison | `2-model-unpaired` | Any | Stratified / independent-sample bootstrap & permutation tests | **Implemented** (`apoptosis evaluate`) |
| 20 | Label-Free Distribution Drift Check | `label-free-drift` | None | PSI, KS test, Wasserstein / JS divergence on inputs & predictions | Planned |

---

## Proposed Build Milestones on `capability_setting`

1. **Milestone 1 — Core Statistical & Topology Primitives (`apoptosis.stats`)**
   - `1-model` cold-start target gate (Scenarios 3, 6)
   - Multi-slice + Holm-Bonferroni FWER correction (Scenario 16)
   - Multi-dimensional non-inferiority ($-\Delta$) gate (Scenario 15)
   - Unpaired / stratified shadow traffic comparison (Scenario 19)
   - Label-free distribution drift checks: PSI, KS, JS/Wasserstein (Scenario 20)
2. **Milestone 2 — Human Panel & LLM Judge Calibration (`apoptosis.judge`)**
   - Inter-rater reliability: Cohen's $\kappa$, Fleiss' $\kappa$, Krippendorff's $\alpha$, outlier rater detection (Scenarios 2, 4)
   - Position-swapped pairwise LLM judge + LLM Jury ensemble + golden-human calibration ceiling (Scenarios 5, 7, 8, 9, 10)
3. **Milestone 3 — Domain Cost, Censoring, Classification & Rules (`apoptosis.simulation`, `apoptosis.rules`)**
   - Asymmetric forecast cost & Newsvendor + right-censored stockout handling (Scenarios 11, 12)
   - Classification/ranking FP/FN cost & calibration checks (Scenario 13)
   - Deterministic rule engine: JSON schema, regex, SQL/custom assertions (Scenario 14)
4. **Milestone 4 — Efficiency SLAs & Agentic Trajectories (`apoptosis.sla`, `apoptosis.agents`)**
   - Quality-vs.-efficiency Pareto gate (Scenario 17)
   - Multi-step agent trajectory & tool-call evaluator (Scenario 18)
5. **Milestone 5 — Unified Capability Config & Orchestrator (`ReleaseGate`)**
   - Declarative YAML config + CLI routing across all 20 scenarios.
