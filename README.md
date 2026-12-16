# apoptosis


**apoptosis** is a general-purpose automated release-gating engine (**`SHIP`** vs. **`DO NOT SHIP`**) for machine learning models, AI agents, and LLM pipelines.

Instead of leaving deployment decisions to gut instinct or static accuracy averages that hide catastrophic edge cases, `apoptosis` sits inside your CI/CD pipeline (GitHub Actions, GitLab CI, Databricks workflows) and acts as a strict statistical, quality, financial, and SLA checkpoint before any Challenger model replaces a production Champion.

---

## What `apoptosis` Checks

1. **Statistical Significance & Slice Safety (`apoptosis.stats`)**
   - Runs **paired bootstrapping** and **Holm-Bonferroni** multiple-testing corrections across hundreds of data slices (SKUs, user cohorts, task categories).
   - Catches silent segment cannibalization even when overall averages look flat or improved.
2. **Debiased LLM-as-a-Judge (`apoptosis.judge`)**
   - Enforces **position-swapped pairwise grading** `(A, B)` and `(B, A)` to neutralize position bias.
   - Checks **Cohen's Kappa** agreement against a golden human-labeled dataset and halts the pipeline if the judge drifts.
3. **Domain Cost Simulation (`apoptosis.cost`)**
   - Plugs predictions into a domain cost simulator (e.g., `NewsvendorSimulator` for perishable inventory waste vs. stockout/churn) to verify real-world financial margin gains rather than just academic metrics like RMSE.
4. **Operational SLA Guardrails (`apoptosis.sla`)**
   - Enforces strict **p95 latency**, **throughput**, and **token/request cost** guardrails alongside quality checks.

---

## Installation

```bash
uv sync
# With optional extras:
uv sync --extra parquet --extra mlflow --extra opik
```

---

## Quickstart

### 1. CLI in CI/CD (`uv run apoptosis gate`)

Compare Champion and Challenger evaluation runs (JSON, JSONL, CSV, Parquet, or `mlflow://` / `opik://` URIs). Exits with `0` for **`SHIP`** or `1` for **`DO NOT SHIP`**:

```bash
uv run apoptosis gate \
  --champion path/to/champion.json \
  --challenger path/to/challenger.json \
  --metric score \
  --slice-col sku_id \
  --max-p95-ms 250 \
  --json
```

### 2. Built-In Reference Benchmark (`uv run apoptosis benchmark`)

Run the included end-to-end **supermarket fresh-bread fulfillment simulation** (120 SKUs, censored stockout demand, Store Manager Co-Pilot with position-swapped LLM judge & golden human labels, Newsvendor waste-vs.-churn math, and SLA checks):

```bash
# Run a strong challenger (expected: SHIP, exit 0)
uv run apoptosis benchmark --scenario ship

# Run a deceptive challenger with lower RMSE that loses money / breaks a slice (expected: DO NOT SHIP, exit 1)
uv run apoptosis benchmark --scenario regression
```

### 3. Python SDK

```python
import pandas as pd
from apoptosis import (
    GateConfig,
    NewsvendorSimulator,
    ReleaseGate,
)

champion_df = pd.read_json("champion.json")
challenger_df = pd.read_json("challenger.json")

config = GateConfig(
    metric_col="score",
    slice_col="sku_id",
    higher_is_better=True,
    max_p95_latency_ms=250.0,
)

gate = ReleaseGate(
    config=config,
    cost_simulator=NewsvendorSimulator(
        unit_price=4.50,
        unit_cost=1.40,
        salvage_value=0.30,
        stockout_penalty=2.00,
    ),
)

decision = gate.evaluate(champion_df, challenger_df)
print(decision.verdict)  # GateVerdict.SHIP or GateVerdict.DO_NOT_SHIP
```

---

## Docker

```bash
docker build -t apoptosis:latest .
docker run --rm apoptosis:latest benchmark --scenario ship
```

---

## Project Structure

```text
apoptosis/
├── pyproject.toml
├── Dockerfile
├── AGENTS.md
├── README.md
├── src/
│   └── apoptosis/
│       ├── __init__.py
│       ├── benchmark.py
│       ├── gate.py
│       ├── loaders.py
│       ├── models.py
│       ├── sla.py
│       ├── cli/
│       ├── judge/
│       ├── simulation/
│       ├── stats/
│       └── utils/
├── tutorial/
│   ├── 01_censored_demand/
│   ├── 02_newsvendor_economics/
│   ├── 03_flat_tests_and_risk/
│   ├── 04_slm_copilot_lora_dpo/
│   ├── 05_quantization_serving/
│   └── 06_end_to_end_gate/
├── data/
│   └── synthetic_grocery/
└── tests/
    ├── test_cost.py
    ├── test_gate_and_benchmark.py
    ├── test_judge.py
    ├── test_sla.py
    └── test_stats.py
```

---

## Running Tests

```bash
uv run pytest
```
