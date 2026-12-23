"""Unified YAML evaluation configuration connecting data sources, columns, and thresholds."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd  # type: ignore[import-untyped]
import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from apoptosis.capabilities import CapabilityProfile
from apoptosis.loaders import DataSourceConfig
from apoptosis.models import ComparisonConfig


class SafeguardConfig(BaseModel):
    """Configuration for a secondary safeguard metric checked for non-inferiority."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., description="Human-readable name of the safeguard metric.")
    champion_col: str = Field(..., description="Column containing Champion safeguard scores.")
    challenger_col: str = Field(..., description="Column containing Challenger safeguard scores.")
    higher_is_better: bool = Field(
        default=True,
        description=(
            "True if higher values are better; False for error/latency/hallucination rates."
        ),
    )
    margin: float | None = Field(
        default=None,
        ge=0.0,
        description=(
            "Optional non-inferiority margin override "
            "(falls back to hyperparameters.non_inferiority_margin)."
        ),
    )


class ColumnMapping(BaseModel):
    """Declares which model, annotation, and dimension columns exist in the dataset."""

    model_config = ConfigDict(extra="forbid")

    champion_col: str | None = Field(default=None, description="Champion output/score column.")
    challenger_col: str | None = Field(default=None, description="Challenger output/score column.")
    paired_items: bool = Field(
        default=True,
        description="True if Champion and Challenger are evaluated on the exact same items.",
    )
    human_annotation_cols: list[str] = Field(
        default_factory=list,
        description="1 column = single human annotator; >=2 columns = human panel.",
    )
    llm_judge_cols: list[str] = Field(
        default_factory=list,
        description="1 column = single LLM judge; >=2 columns = LLM jury.",
    )
    position_swapped_judge: bool = Field(
        default=False,
        description="True if LLM judge was run in both (A, B) and (B, A) orderings.",
    )
    ground_truth_numeric_col: str | None = Field(
        default=None,
        description="Observed numeric outcome column (e.g., actual demand or margin).",
    )
    stock_col: str | None = Field(
        default=None,
        description="Available inventory/cap column indicating right-censoring on stockouts.",
    )
    ground_truth_label_col: str | None = Field(
        default=None,
        description="Ground-truth classification/ranking label column.",
    )
    rule_cols: list[str] = Field(
        default_factory=list,
        description="Boolean/numeric deterministic rule assertion columns.",
    )
    trajectory_col: str | None = Field(
        default=None,
        description="Agentic multi-step trajectory / tool-call column.",
    )
    slice_col: str | None = Field(
        default=None,
        description="Subgroup/slice column (e.g., sku_id, cohort) for Holm-Bonferroni.",
    )
    secondary_metric_cols: list[str] = Field(
        default_factory=list,
        description="Safeguard metric columns checked for non-inferiority.",
    )
    safeguards: list[SafeguardConfig] = Field(
        default_factory=list,
        description="Paired Champion/Challenger safeguard metrics for Scenario 15 non-inferiority.",
    )
    efficiency_cols: list[str] = Field(
        default_factory=list,
        description="Latency, token, or dollar cost columns for Pareto SLA checks.",
    )
    precomputed_scores: bool | None = Field(
        default=None,
        description=(
            "Evaluate numeric model columns directly without human annotations; "
            "auto-detected from DataFrame dtypes when None."
        ),
    )


class ThresholdSettings(ComparisonConfig):
    """Statistical and release-gate thresholds."""

    model_config = ConfigDict(extra="forbid")

    target_floor: float | None = Field(
        default=None,
        description="Minimum quality floor T for 1-model (cold-start) evaluation.",
    )
    non_inferiority_margin: float = Field(
        default=0.05,
        ge=0.0,
        description="Maximum acceptable regression delta on safeguard metrics.",
    )
    min_rater_agreement: float = Field(
        default=0.4,
        ge=-1.0,
        le=1.0,
        description=(
            "Minimum inter-rater agreement (Fleiss' kappa / Krippendorff's alpha) "
            "required to trust a multi-human panel."
        ),
    )


class DataConfig(BaseModel):
    """Data source and column mapping configuration."""

    model_config = ConfigDict(extra="forbid")

    source: DataSourceConfig | None = Field(
        default=None,
        description="Data source configuration (optional when passing data=df to evaluate()).",
    )
    columns: ColumnMapping = Field(default_factory=ColumnMapping)


class EvaluationConfig(BaseModel):
    """Top-level YAML configuration declaring data and hyperparameters."""

    model_config = ConfigDict(extra="forbid")

    data: DataConfig
    hyperparameters: ThresholdSettings = Field(default_factory=ThresholdSettings)

    @model_validator(mode="before")
    @classmethod
    def _normalize_legacy_layout(cls, value: Any) -> Any:
        """Accept legacy top-level {source, columns, thresholds} dicts/YAML."""
        if isinstance(value, dict) and "data" not in value and "source" in value:
            data_section: dict[str, Any] = {"source": value["source"]}
            if "columns" in value:
                data_section["columns"] = value["columns"]
            normalized: dict[str, Any] = {"data": data_section}
            if "hyperparameters" in value:
                normalized["hyperparameters"] = value["hyperparameters"]
            elif "thresholds" in value:
                normalized["hyperparameters"] = value["thresholds"]
            for extra_key, extra_val in value.items():
                if extra_key not in {"source", "columns", "hyperparameters", "thresholds"}:
                    normalized[extra_key] = extra_val
            return normalized
        return value

    @property
    def source(self) -> DataSourceConfig | None:
        """Return the configured data source, if any."""
        return self.data.source

    @property
    def columns(self) -> ColumnMapping:
        """Return the configured column mapping."""
        return self.data.columns

    @property
    def thresholds(self) -> ThresholdSettings:
        """Return the configured statistical and release-gate thresholds."""
        return self.hyperparameters

    @classmethod
    def from_file(cls, path: str | Path) -> EvaluationConfig:
        """Load an EvaluationConfig from a YAML or JSON file."""
        file_path = Path(path)
        if file_path.suffix.lower() in {".yaml", ".yml"}:
            data = yaml.safe_load(file_path.read_text(encoding="utf-8")) or {}
            return cls.model_validate(data)
        return cls.model_validate_json(file_path.read_text(encoding="utf-8"))

    def declared_columns(self) -> list[str]:
        """Return all unique non-None column names declared in this config."""
        cols = self.columns
        raw = [
            cols.champion_col,
            cols.challenger_col,
            cols.ground_truth_numeric_col,
            cols.stock_col,
            cols.ground_truth_label_col,
            cols.trajectory_col,
            cols.slice_col,
            *cols.human_annotation_cols,
            *cols.llm_judge_cols,
            *cols.rule_cols,
            *cols.secondary_metric_cols,
            *cols.efficiency_cols,
            *(sg.champion_col for sg in cols.safeguards),
            *(sg.challenger_col for sg in cols.safeguards),
        ]
        return list(dict.fromkeys(c for c in raw if c is not None))

    def to_capability_profile(self, df: pd.DataFrame | None = None) -> CapabilityProfile:
        """Convert declared columns (optionally validated against df) into CapabilityProfile."""
        cols = self.columns
        if df is not None:
            available = set(df.columns)
            missing = [c for c in self.declared_columns() if c not in available]
            if missing:
                raise ValueError(f"Declared columns not found in dataset: {missing}")

        has_explicit_grader = any([
            cols.human_annotation_cols,
            cols.llm_judge_cols,
            cols.ground_truth_numeric_col is not None,
            cols.stock_col is not None,
            cols.ground_truth_label_col is not None,
            cols.rule_cols,
            cols.trajectory_col is not None,
        ])
        if cols.precomputed_scores is True:
            has_precomputed_scores = True
        elif cols.precomputed_scores is None and df is not None and not has_explicit_grader:
            model_cols = [c for c in (cols.champion_col, cols.challenger_col) if c is not None]
            has_precomputed_scores = bool(model_cols) and all(
                pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_bool_dtype(df[c])
                for c in model_cols
            )
        else:
            has_precomputed_scores = False

        return CapabilityProfile(
            has_champion=cols.champion_col is not None,
            has_challenger=cols.challenger_col is not None,
            paired_items=cols.paired_items,
            human_raters=len(cols.human_annotation_cols),
            llm_judges=len(cols.llm_judge_cols),
            has_position_swapped_judge=cols.position_swapped_judge,
            has_ground_truth_numeric=cols.ground_truth_numeric_col is not None,
            has_censored_outcomes=(
                cols.ground_truth_numeric_col is not None and cols.stock_col is not None
            ),
            has_ground_truth_labels=cols.ground_truth_label_col is not None,
            has_deterministic_rules=len(cols.rule_cols) > 0,
            has_agent_trajectory=cols.trajectory_col is not None,
            has_precomputed_scores=has_precomputed_scores,
            has_slices=cols.slice_col is not None,
            has_secondary_metrics=(
                len(cols.safeguards) > 0 or len(cols.secondary_metric_cols) > 0
            ),
            has_efficiency_metrics=len(cols.efficiency_cols) > 0,
        )
