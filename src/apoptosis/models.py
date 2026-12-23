"""Core data models for apoptosis release-gating decisions and statistical results."""

from __future__ import annotations

import json
from enum import Enum
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field


class GateVerdict(str, Enum):
    """Preliminary or final release-gate decision."""

    SHIP = "SHIP"
    DO_NOT_SHIP = "DO NOT SHIP"
    INCONCLUSIVE = "INCONCLUSIVE"


class ComparisonConfig(BaseModel):
    """Configuration for the paired p-value comparator and Go/No-Go rule."""

    model_config = ConfigDict(extra="forbid")

    metric_name: str = Field(
        default="score",
        description="Name of the metric being evaluated (e.g., exact_match, net_margin_eur).",
    )
    alpha: float = Field(default=0.05, gt=0.0, lt=1.0, description="Significance level.")
    n_bootstrap: int = Field(default=2000, ge=100, description="Number of bootstrap resamples.")
    min_effect_size: float = Field(
        default=0.0,
        ge=0.0,
        description="Minimum Cohen's dz required to declare a meaningful improvement.",
    )
    min_mean_diff: float = Field(
        default=0.0,
        ge=0.0,
        description="Minimum mean paired difference required to SHIP.",
    )
    higher_is_better: bool = Field(
        default=True,
        description="If False (e.g. error/latency), differences are negated so positive = better.",
    )
    seed: int | None = Field(
        default=None,
        description="Optional explicit RNG seed. If None, derived deterministically from data.",
    )
    power: float = Field(
        default=0.80,
        gt=0.0,
        lt=1.0,
        description="Target statistical power for MDE.",
    )
    min_n: int | None = Field(
        default=30,
        ge=2,
        description="Minimum sample size before emitting a small-n fragility warning.",
    )
    min_slice_n: int = Field(
        default=2,
        ge=2,
        description="Minimum sample size per slice.",
    )
    small_slice_policy: Literal["inconclusive", "merge_other", "warn_skip"] = Field(
        default="inconclusive",
        description="How to handle slices with n < min_slice_n.",
    )

    @classmethod
    def from_file(cls, path: str | Path) -> ComparisonConfig:
        """Load shipping thresholds from a YAML or JSON configuration file."""
        file_path = Path(path)
        suffix = file_path.suffix.lower()
        if suffix in {".yaml", ".yml"}:
            data = yaml.safe_load(file_path.read_text(encoding="utf-8")) or {}
        else:
            data = json.loads(file_path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("hyperparameters"), dict):
            data = data["hyperparameters"]
        return cls.model_validate(data)


class ComparisonResult(BaseModel):
    """Output of a paired Champion vs. Challenger statistical comparison."""

    metric_name: str = "score"
    n: int
    champion_mean: float
    challenger_mean: float
    mean_diff: float
    std_diff: float
    standard_error: float
    ci_lower: float
    ci_upper: float
    confidence_level: float
    p_value: float
    cohens_dz: float
    significant: bool
    verdict: GateVerdict
    reason: str
    mde: float = 0.0
    warnings: list[str] = Field(default_factory=list)
