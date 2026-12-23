# Databricks notebook source
# MAGIC %md
# MAGIC # `apoptosis-eval` Release Gate on Databricks
# MAGIC
# MAGIC Run Champion vs. Challenger release gating directly on a Unity Catalog / Spark table using
# MAGIC `evaluate(cfg, data=spark_df)`.
# MAGIC
# MAGIC **Recommended Runtime:** Databricks Runtime **17.3 LTS** (or **16.4 LTS**, supported cleanly via `pandas>=1.5.0`).

# COMMAND ----------

# MAGIC %pip install apoptosis-eval

# COMMAND ----------

dbutils.library.restartPython()

# COMMAND ----------

# Optional: if using `--explain` or `explain_result_with_model` via Databricks Model Serving:
# import os
# os.environ["LLM_API_KEY"] = dbutils.secrets.get("apoptosis", "llm_key")
# os.environ["LLM_BASE_URL"] = "https://<your-workspace>/serving-endpoints"
# os.environ["LLM_MODEL"] = "<your-endpoint-name>"

from apoptosis import (
    ColumnMapping,
    DataConfig,
    EvaluationConfig,
    SafeguardConfig,
    ThresholdSettings,
    evaluate,
)

# 1. Read the evaluation table (evaluate() projects only declared columns before .toPandas())
spark_df = spark.table("ml.evals.release_candidate")

# 2. Configure the release gate (no Parquet workaround or data.source URI needed)
cfg = EvaluationConfig(
    data=DataConfig(
        columns=ColumnMapping(
            champion_col="champion_score",
            challenger_col="challenger_score",
            slice_col="segment",
            safeguards=[
                SafeguardConfig(
                    name="latency_ms",
                    champion_col="champion_latency_ms",
                    challenger_col="challenger_latency_ms",
                    higher_is_better=False,
                    margin=10.0,
                )
            ],
        )
    ),
    hyperparameters=ThresholdSettings(
        alpha=0.05,
        power=0.80,
        min_n=30,
        min_slice_n=200,
        small_slice_policy="inconclusive",
        non_inferiority_margin=0.02,
    ),
)

# 3. Run the release gate directly on the Spark DataFrame
report = evaluate(cfg, data=spark_df)
print(f"Verdict: {report.verdict.value}")
print(f"Reason:  {report.reason}")

# COMMAND ----------

# 4. Fail the Databricks Job when the gate blocks release
if report.verdict.value == "DO NOT SHIP":
    raise RuntimeError(f"Release blocked ({report.verdict.value}): {report.reason}")
elif report.verdict.value == "INCONCLUSIVE":
    # Choose whether INCONCLUSIVE should warn or block in your workspace policy:
    print(f"WARNING: Release gate INCONCLUSIVE: {report.reason}")
