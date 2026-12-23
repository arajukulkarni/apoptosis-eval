"""Data loaders for local files (CSV, JSON, JSONL, Parquet), MLflow, and Opik."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pandas as pd  # type: ignore[import-untyped]
from pydantic import BaseModel, ConfigDict, Field


class DataSourceConfig(BaseModel):
    """Pointer to evaluation data via local file, MLflow URI, or Opik URI."""

    model_config = ConfigDict(extra="forbid")

    uri: str = Field(
        description=(
            "Local path (e.g. 'data/sample_eval.csv') or connection URI "
            "('mlflow://<run_id>' or 'opik://<project>/<dataset>')."
        )
    )
    tracking_uri: str | None = Field(
        default=None,
        description="Optional MLflow tracking URI or Opik host URL.",
    )
    workspace: str | None = Field(
        default=None,
        description="Optional Opik workspace name.",
    )
    artifact_path: str = Field(
        default="eval_results.json",
        description="Artifact path inside an MLflow run.",
    )


def load_dataframe(source: str | Path | DataSourceConfig) -> pd.DataFrame:
    """Load an evaluation DataFrame from a local file, ``mlflow://``, or ``opik://`` URI."""
    cfg = DataSourceConfig(uri=str(source)) if isinstance(source, (str, Path)) else source
    parsed = urlparse(cfg.uri)
    scheme = parsed.scheme.lower()

    if scheme == "mlflow":
        return _load_from_mlflow(cfg)
    if scheme == "opik":
        return _load_from_opik(cfg)
    if scheme in {"", "file"}:
        path = Path(parsed.path if scheme == "file" else cfg.uri)
        return _load_local_file(path)

    raise ValueError(
        f"Unsupported source URI scheme '{scheme}'. Expected local file, 'mlflow://', or 'opik://'."
    )


def _load_local_file(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"Evaluation data file not found: {path}")
    suffix = path.suffix.lower()
    if suffix == ".csv":
        return pd.read_csv(path)
    if suffix == ".jsonl":
        return pd.read_json(path, lines=True)
    if suffix == ".json":
        return pd.read_json(path)
    if suffix == ".parquet":
        try:
            return pd.read_parquet(path)
        except ImportError as exc:
            raise ImportError(
                "Parquet support requires 'pyarrow'. "
                'Install with: pip install "apoptosis-eval[parquet]"'
            ) from exc
    raise ValueError(
        f"Unsupported file format '{suffix}'. Expected .csv, .json, .jsonl, or .parquet."
    )


def _load_from_mlflow(cfg: DataSourceConfig) -> pd.DataFrame:
    """Load evaluation table/artifact from an MLflow run URI: mlflow://<run_id>."""
    try:
        import mlflow  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ImportError(
            "MLflow support requires the 'mlflow' extra. "
            'Install with: pip install "apoptosis-eval[mlflow]"'
        ) from exc

    parsed = urlparse(cfg.uri)
    run_id = parsed.netloc or parsed.path.lstrip("/")
    if not run_id:
        raise ValueError(f"Invalid MLflow URI '{cfg.uri}'. Expected 'mlflow://<run_id>'.")
    if cfg.tracking_uri:
        mlflow.set_tracking_uri(cfg.tracking_uri)

    local_path = Path(
        mlflow.artifacts.download_artifacts(run_id=run_id, artifact_path=cfg.artifact_path)
    )
    return _load_local_file(local_path)


def _load_from_opik(cfg: DataSourceConfig) -> pd.DataFrame:
    """Load evaluation dataset items from an Opik URI: opik://<dataset_name>."""
    try:
        import opik  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ImportError(
            "Opik support requires the 'opik' extra. "
            'Install with: pip install "apoptosis-eval[opik]"'
        ) from exc

    parsed = urlparse(cfg.uri)
    dataset_name = parsed.netloc or parsed.path.lstrip("/")
    if not dataset_name:
        raise ValueError(f"Invalid Opik URI '{cfg.uri}'. Expected 'opik://<dataset_name>'.")

    client_kwargs: dict[str, Any] = {}
    if cfg.workspace:
        client_kwargs["workspace"] = cfg.workspace
    if cfg.tracking_uri:
        client_kwargs["host"] = cfg.tracking_uri

    client = opik.Opik(**client_kwargs)
    dataset = client.get_dataset(name=dataset_name)
    items = dataset.get_items()
    return pd.DataFrame(items)
