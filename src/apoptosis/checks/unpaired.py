"""Unpaired / shadow-traffic Champion vs. Challenger release-gate test (Scenario 19)."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
from pydantic import BaseModel, Field

from apoptosis.checks.decision import decide_superiority_verdict
from apoptosis.models import ComparisonConfig, GateVerdict
from apoptosis.stats.power import compute_mde_from_se
from apoptosis.stats.unpaired import compute_unpaired_bootstrap_stats


class UnpairedComparisonResult(BaseModel):
    """Output of an unpaired Champion vs. Challenger statistical comparison."""

    metric_name: str = "score"
    n_champion: int
    n_challenger: int
    champion_mean: float
    challenger_mean: float
    mean_diff: float
    standard_error: float
    ci_lower: float
    ci_upper: float
    confidence_level: float
    p_value: float
    cohens_d: float
    significant: bool
    verdict: GateVerdict
    reason: str
    mde: float = 0.0
    warnings: list[str] = Field(default_factory=list)


def run_unpaired_comparison_test(
    champion_scores: Sequence[float] | np.ndarray,
    challenger_scores: Sequence[float] | np.ndarray,
    config: ComparisonConfig | None = None,
) -> UnpairedComparisonResult:
    """Run unpaired Champion vs. Challenger test and return gated UnpairedComparisonResult."""
    cfg = config or ComparisonConfig()
    stats = compute_unpaired_bootstrap_stats(
        champion_scores,
        challenger_scores,
        alpha=cfg.alpha,
        n_bootstrap=cfg.n_bootstrap,
        higher_is_better=cfg.higher_is_better,
        seed=cfg.seed,
    )
    significant = stats.p_value < cfg.alpha
    verdict, reason = decide_superiority_verdict(
        mean_diff=stats.mean_diff,
        p_value=stats.p_value,
        cohens_dz=stats.cohens_d,
        significant=significant,
        cfg=cfg,
    )
    min_obs = min(stats.n_champion, stats.n_challenger)
    mde = compute_mde_from_se(
        stats.standard_error,
        alpha=cfg.alpha,
        power=cfg.power,
        n_tests=1,
        n=min_obs,
    )
    warnings: list[str] = []
    if cfg.min_n is not None and min_obs < cfg.min_n:
        warnings.append(
            f"Small sample size (n={min_obs} < min_n={cfg.min_n}): result may be fragile."
        )
    return UnpairedComparisonResult(
        metric_name=cfg.metric_name,
        n_champion=stats.n_champion,
        n_challenger=stats.n_challenger,
        champion_mean=stats.champion_mean,
        challenger_mean=stats.challenger_mean,
        mean_diff=stats.mean_diff,
        standard_error=stats.standard_error,
        ci_lower=stats.ci_lower,
        ci_upper=stats.ci_upper,
        confidence_level=stats.confidence_level,
        p_value=stats.p_value,
        cohens_d=stats.cohens_d,
        significant=significant,
        verdict=verdict,
        reason=reason,
        mde=mde,
        warnings=warnings,
    )
