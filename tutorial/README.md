# `apoptosis` 6-Module Engineering Curriculum

Hands-on, runnable modules demonstrating *why* naive ML & LLM evaluations fail in production—using a self-contained **supermarket fresh-bread fulfillment** case study.

## Modules

1. **[01_censored_demand](01_censored_demand/README.md)** — Raw POS sales vs. true demand (stockout censoring & survival uncensoring).
2. **[02_newsvendor_economics](02_newsvendor_economics/README.md)** — Why lower RMSE can still lose money; Newsvendor waste vs. churn math.
3. **[03_flat_tests_and_risk](03_flat_tests_and_risk/README.md)** — Multi-SKU p-hacking, Holm-Bonferroni correction & segment cannibalization.
4. **[04_slm_copilot_lora_dpo](04_slm_copilot_lora_dpo/README.md)** — LoRA/DPO Store Manager Co-Pilot alignment, position-swapped LLM judge & Cohen's Kappa.
5. **[05_quantization_serving](05_quantization_serving/README.md)** — 4-bit quantization, KV-cache/batching tradeoffs, and p95 latency/cost SLA gates.
6. **[06_end_to_end_gate](06_end_to_end_gate/README.md)** — Live CI/CD `ReleaseGate` demo (`SHIP` vs. `DO NOT SHIP`).

## Running a Module

```bash
PYTHONPATH=src python3 tutorial/01_censored_demand/run.py
```
