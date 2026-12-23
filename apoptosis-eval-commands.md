# Running with `apoptosis-eval` (PyPI Package Commands)

Quick reference for running the **`apoptosis`** CLI after installing **`apoptosis-eval`** from PyPI (no repository clone or `.venv` required).

> For local repository development, `pytest`, and scenario-by-scenario verification tests inside the repo, see [commands.md](commands.md).

---

## 1. Install & Verify

```bash
# Install from PyPI
pip install apoptosis-eval

# With optional data-source / tracker extras
pip install "apoptosis-eval[parquet,mlflow,opik]"

# Or install globally as a CLI tool with uv
uv tool install apoptosis-eval

# Verify installation
apoptosis --help
python -c "import apoptosis; print(apoptosis.__name__)"

# Or run ephemerally without installing
uvx --from apoptosis-eval apoptosis --help
```

---

## 2. CLI Exit Codes

| Exit Code | Meaning | Typical CI Action |
|---:|---|---|
| `0` | **`SHIP`** — all release gates passed | Allow merge / deploy |
| `1` | **`DO NOT SHIP`** — regression, inferiority, or quality/agreement gate failed | Block release |
| `2` | **Usage / Config Error** — invalid flags, missing file/column, or config typo | Fail pipeline as broken config |
| `3` | **`INCONCLUSIVE`** — insufficient sample size / power (`MDE > margin` or small slice) | Warn, request more data, or block |

---

## 3. Power & Sample-Size Planning (`apoptosis plan`)

Estimate how many labeled rows you need **before** running an evaluation, or preview which scenarios/checks a config triggers:

```bash
# Sample-size planning from an explicit pilot SD (10 slices, target MDE 0.05, 80% power)
apoptosis plan --power --target-mde 0.05 --n-slices 10 --sd 0.45
apoptosis plan --power --target-mde 0.05 --n-slices 10 --sd 0.45 --json

# Sample-size planning using pilot SD estimated from an EvaluationConfig dataset
apoptosis plan --power --config evaluation_config.yaml --target-mde 0.05 --n-slices 4

# Preview resolved capabilities & checks for a config
apoptosis plan --config evaluation_config.yaml
apoptosis plan --config evaluation_config.yaml --json

# Validate config structure only (without loading data)
apoptosis plan --config evaluation_config.yaml --no-validate-data
```

---

## 4. Direct File Comparison (`apoptosis compare`)

Run a paired Champion vs. Challenger check directly on a CSV, JSON, or JSONL file:

```bash
# Auto-detect mode (exact-match vs. numeric scores) with config thresholds
apoptosis compare --input eval.csv --config evaluation_config.yaml --short
apoptosis compare --input eval.csv --config evaluation_config.yaml --long --json

# Explicit exact-match against human annotations
apoptosis compare \
  --input eval.csv \
  --champion-col champion_output \
  --challenger-col challenger_output \
  --annotation-col human_annotation \
  --mode exact-match

# Pre-computed numeric scores (higher is better)
apoptosis compare \
  --input scores.csv \
  --champion-col champion_score \
  --challenger-col challenger_score \
  --mode scores \
  --json

# Pre-computed numeric latency/error (lower is better)
apoptosis compare \
  --input latency.csv \
  --champion-col champion_ms \
  --challenger-col challenger_ms \
  --mode scores \
  --lower-is-better

# Pairwise human preferences (JSONL)
apoptosis compare --input prefs.jsonl --mode pairwise --json

# Append a plain-English LLM explanation (requires LLM_API_KEY, LLM_BASE_URL, LLM_MODEL)
apoptosis compare --input eval.csv --config evaluation_config.yaml --short --explain
```

---

## 5. Config-Driven Release Gate (`apoptosis evaluate`)

Run the full capability-resolved pipeline (paired, cold start, multi-human agreement, non-inferiority safeguards, Holm-Bonferroni slices, and unpaired shadow traffic):

```bash
# Run full evaluation (short or long text / JSON)
apoptosis evaluate --config evaluation_config.yaml --short
apoptosis evaluate --config evaluation_config.yaml --short --json
apoptosis evaluate --config evaluation_config.yaml --long
apoptosis evaluate --config evaluation_config.yaml --long --json

# With plain-English LLM explanation
apoptosis evaluate --config evaluation_config.yaml --short --explain
apoptosis evaluate --config evaluation_config.yaml --short --json --explain
```

### Example `evaluation_config.yaml` (Slices + Non-Inferiority + Power Guardrails)

```yaml
data:
  source:
    uri: eval.csv          # Also supports .json, .jsonl, .parquet, mlflow://..., opik://...
  columns:
    champion_col: champion_output
    challenger_col: challenger_output
    human_annotation_cols: [human_annotation]
    slice_col: segment
    safeguards:
      - name: hallucination
        champion_col: champion_hallucination
        challenger_col: challenger_hallucination
        higher_is_better: false
        margin: 0.05

hyperparameters:
  alpha: 0.05
  power: 0.80
  n_bootstrap: 2000
  min_n: 30
  min_slice_n: 20
  small_slice_policy: inconclusive   # inconclusive | merge_other | warn_skip
  seed: 42
```

---

## 6. CI/CD Snippet (Handling Exit Codes `0`, `1`, `2`, `3`)

```bash
set +e
apoptosis evaluate --config evaluation_config.yaml --short --json > verdict.json
code=$?
set -e

case "$code" in
  0) echo "SHIP: all gates passed." ;;
  1) echo "DO NOT SHIP: regression or safeguard failure." && exit 1 ;;
  2) echo "ERROR: invalid config or CLI usage." && exit 2 ;;
  3) echo "INCONCLUSIVE: insufficient sample size or power." && exit 3 ;;
  *) echo "Unexpected exit code: $code" && exit "$code" ;;
esac
```

---

## 7. Python API & Databricks (`evaluate(cfg, data=df)`)

Run the config-driven release gate directly on an in-memory `pandas.DataFrame` or Spark DataFrame (see [examples/databricks/](examples/databricks/)):

```python
from apoptosis import ColumnMapping, DataConfig, EvaluationConfig, ThresholdSettings, evaluate

spark_df = spark.table("ml.evals.release_candidate")
cfg = EvaluationConfig(
    data=DataConfig(
        columns=ColumnMapping(
            champion_col="champion_score",
            challenger_col="challenger_score",
            slice_col="segment",
        )
    ),
    hyperparameters=ThresholdSettings(alpha=0.05, min_n=30, min_slice_n=200),
)
report = evaluate(cfg, data=spark_df)
if report.verdict.value == "DO NOT SHIP":
    raise RuntimeError(f"Release blocked: {report.reason}")
```
