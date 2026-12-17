"""Multi-dimensional non-inferiority safeguard checks (Scenario 15: CI_lower > -Delta)."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd  # type: ignore[import-untyped]
from pydantic import BaseModel

from apoptosis.config import SafeguardConfig
from apoptosis.models import ComparisonConfig, GateVerdict
from apoptosis.stats.bootstrap import compute_paired_bootstrap_stats


def decide_non_inferiority_verdict(
    *,
    ci_lower: float,
    margin: float,
) -> tuple[GateVerdict, str]:
    """Return SHIP iff ci_lower > -margin, else DO_NOT_SHIP."""
    if margin < 0.0:
        raise ValueError(f"Non-inferiority margin must be >= 0.0, got {margin}.")
    threshold = -margin
    if ci_lower > threshold:
        return (
            GateVerdict.SHIP,
            f"Non-inferiority passed (CI lower={ci_lower:+.4f} > {threshold:+.4f}).",
        )
    return (
        GateVerdict.DO_NOT_SHIP,
        f"Non-inferiority failed (CI lower={ci_lower:+.4f} <= {threshold:+.4f}).",
    )


class SafeguardResult(BaseModel):
    """Statistical summary and non-inferiority verdict for a single safeguard metric."""

    name: str
    margin: float
    higher_is_better: bool
    n: int
    champion_mean: float
    challenger_mean: float
    mean_diff: float
    std_diff: float
    standard_error: float
    ci_lower: float
    ci_upper: float
    confidence_level: float
    verdict: GateVerdict
    reason: str


class NonInferiorityReport(BaseModel):
    """Aggregated non-inferiority report across all configured safeguards."""

    safeguards: list[SafeguardResult]
    failed_safeguards: list[str]
    verdict: GateVerdict
    reason: str


def run_non_inferiority_test(
    champion_scores: Sequence[float] | np.ndarray,
    challenger_scores: Sequence[float] | np.ndarray,
    *,
    name: str = "safeguard",
    margin: float = 0.05,
    higher_is_better: bool = True,
    config: ComparisonConfig | None = None,
) -> SafeguardResult:
    """Run a paired bootstrap non-inferiority test against -margin."""
    if margin < 0.0:
        raise ValueError(f"Non-inferiority margin must be >= 0.0, got {margin}.")
    cfg = config or ComparisonConfig()
    stats = compute_paired_bootstrap_stats(
        list(champion_scores) if not isinstance(champion_scores, np.ndarray) else champion_scores,
        list(challenger_scores)
        if not isinstance(challenger_scores, np.ndarray)
        else challenger_scores,
        alpha=cfg.alpha,
        n_bootstrap=cfg.n_bootstrap,
        higher_is_better=higher_is_better,
        seed=cfg.seed,
    )
    verdict, reason = decide_non_inferiority_verdict(ci_lower=stats.ci_lower, margin=margin)
    return SafeguardResult(
        name=name,
        margin=margin,
        higher_is_better=higher_is_better,
        n=stats.n,
        champion_mean=stats.champion_mean,
        challenger_mean=stats.challenger_mean,
        mean_diff=stats.mean_diff,
        std_diff=stats.std_diff,
        standard_error=stats.standard_error,
        ci_lower=stats.ci_lower,
        ci_upper=stats.ci_upper,
        confidence_level=stats.confidence_level,
        verdict=verdict,
        reason=reason,
    )


def run_safeguard_suite(
    df: pd.DataFrame,
    safeguards: Sequence[SafeguardConfig],
    *,
    default_margin: float = 0.05,
    config: ComparisonConfig | None = None,
) -> NonInferiorityReport:
    """Evaluate a list of SafeguardConfig items against df and aggregate verdicts."""
    if not safeguards:
        raise ValueError("At least one safeguard configuration is required.")
    if default_margin < 0.0:
        raise ValueError(f"default_margin must be >= 0.0, got {default_margin}.")

    results: list[SafeguardResult] = []
    failed: list[str] = []
    for sg in safeguards:
        margin = sg.margin if sg.margin is not None else default_margin
        res = run_non_inferiority_test(
            df[sg.champion_col].to_numpy(),
            df[sg.challenger_col].to_numpy(),
            name=sg.name,
            margin=margin,
            higher_is_better=sg.higher_is_better,
            config=config,
        )
        results.append(res)
        if res.verdict is GateVerdict.DO_NOT_SHIP:
            failed.append(res.name)

    if failed:
        return NonInferiorityReport(
            safeguards=results,
            failed_safeguards=failed,
            verdict=GateVerdict.DO_NOT_SHIP,
            reason=f"Non-inferiority failed for safeguard(s): {failed}.",
        )
    return NonInferiorityReport(
        safeguards=results,
        failed_safeguards=[],
        verdict=GateVerdict.SHIP,
        reason=f"All {len(results)} safeguard(s) passed non-inferiority.",
    )
