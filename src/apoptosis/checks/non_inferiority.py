"""Multi-dimensional non-inferiority safeguard checks (Scenario 15: CI_lower > -Delta)."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd  # type: ignore[import-untyped]
from pydantic import BaseModel, Field

from apoptosis.checks.paired import align_paired_series
from apoptosis.config import SafeguardConfig
from apoptosis.models import ComparisonConfig, GateVerdict
from apoptosis.stats.bootstrap import compute_paired_bootstrap_stats
from apoptosis.stats.power import compute_mde_from_se


def decide_non_inferiority_verdict(
    *,
    ci_lower: float,
    ci_upper: float,
    margin: float,
    mde: float = 0.0,
) -> tuple[GateVerdict, str]:
    """Apply 3-way non-inferiority decision rule against -margin."""
    if margin < 0.0:
        raise ValueError(f"Non-inferiority margin must be >= 0.0, got {margin}.")
    threshold = -margin
    if ci_upper < threshold:
        return (
            GateVerdict.DO_NOT_SHIP,
            f"Non-inferiority failed (CI upper={ci_upper:+.4f} < {threshold:+.4f}).",
        )
    if ci_lower > threshold and (margin == 0.0 or mde <= margin):
        return (
            GateVerdict.SHIP,
            f"Non-inferiority passed (CI lower={ci_lower:+.4f} > {threshold:+.4f}).",
        )
    return (
        GateVerdict.INCONCLUSIVE,
        "Not enough data to certify non-inferiority "
        f"(CI=[{ci_lower:+.4f}, {ci_upper:+.4f}], threshold={threshold:+.4f}, mde={mde:.4f}).",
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
    mde: float = 0.0
    verdict: GateVerdict
    reason: str


class NonInferiorityReport(BaseModel):
    """Aggregated non-inferiority report across all configured safeguards."""

    safeguards: list[SafeguardResult]
    failed_safeguards: list[str]
    inconclusive_safeguards: list[str] = Field(default_factory=list)
    verdict: GateVerdict
    reason: str


class NonInferiorityChecker:
    """Checker for single and multi-dimensional non-inferiority safeguard gates."""

    def __init__(
        self,
        *,
        default_margin: float = 0.05,
        config: ComparisonConfig | None = None,
    ) -> None:
        """Initialize the checker with default non-inferiority margin and config."""
        if default_margin < 0.0:
            raise ValueError(f"default_margin must be >= 0.0, got {default_margin}.")
        self.default_margin = default_margin
        self.cfg = config or ComparisonConfig()

    def check_single(
        self,
        champion_scores: Sequence[float] | np.ndarray | pd.Series,
        challenger_scores: Sequence[float] | np.ndarray | pd.Series,
        *,
        name: str = "safeguard",
        margin: float | None = None,
        higher_is_better: bool = True,
    ) -> SafeguardResult:
        """Run a paired bootstrap non-inferiority test against -margin."""
        resolved_margin = self.default_margin if margin is None else margin
        if resolved_margin < 0.0:
            raise ValueError(f"Non-inferiority margin must be >= 0.0, got {resolved_margin}.")

        aligned_champ, aligned_chal = align_paired_series(champion_scores, challenger_scores)
        champ = (
            list(aligned_champ)
            if not isinstance(aligned_champ, np.ndarray)
            else aligned_champ
        )
        chal = (
            list(aligned_chal)
            if not isinstance(aligned_chal, np.ndarray)
            else aligned_chal
        )
        stats = compute_paired_bootstrap_stats(
            champ,
            chal,
            alpha=self.cfg.alpha,
            n_bootstrap=self.cfg.n_bootstrap,
            higher_is_better=higher_is_better,
            seed=self.cfg.seed,
        )
        mde = compute_mde_from_se(
            stats.standard_error,
            alpha=self.cfg.alpha,
            power=self.cfg.power,
            n_tests=1,
            n=stats.n,
        )
        verdict, reason = decide_non_inferiority_verdict(
            ci_lower=stats.ci_lower,
            ci_upper=stats.ci_upper,
            margin=resolved_margin,
            mde=mde,
        )
        return SafeguardResult(
            name=name,
            margin=resolved_margin,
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
            mde=mde,
            verdict=verdict,
            reason=reason,
        )

    def run_suite(
        self,
        df: pd.DataFrame,
        safeguards: Sequence[SafeguardConfig],
    ) -> NonInferiorityReport:
        """Evaluate all SafeguardConfig items against df and aggregate verdicts."""
        if not safeguards:
            raise ValueError("At least one safeguard configuration is required.")

        results: list[SafeguardResult] = []
        failed: list[str] = []
        inconclusive: list[str] = []
        for sg in safeguards:
            res = self.check_single(
                df[sg.champion_col].to_numpy(),
                df[sg.challenger_col].to_numpy(),
                name=sg.name,
                margin=sg.margin,
                higher_is_better=sg.higher_is_better,
            )
            results.append(res)
            if res.verdict is GateVerdict.DO_NOT_SHIP:
                failed.append(res.name)
            elif res.verdict is GateVerdict.INCONCLUSIVE:
                inconclusive.append(res.name)

        if failed:
            return NonInferiorityReport(
                safeguards=results,
                failed_safeguards=failed,
                inconclusive_safeguards=inconclusive,
                verdict=GateVerdict.DO_NOT_SHIP,
                reason=f"Non-inferiority failed for safeguard(s): {failed}.",
            )
        if inconclusive:
            return NonInferiorityReport(
                safeguards=results,
                failed_safeguards=[],
                inconclusive_safeguards=inconclusive,
                verdict=GateVerdict.INCONCLUSIVE,
                reason=f"Non-inferiority inconclusive for safeguard(s): {inconclusive}.",
            )
        return NonInferiorityReport(
            safeguards=results,
            failed_safeguards=[],
            inconclusive_safeguards=[],
            verdict=GateVerdict.SHIP,
            reason=f"All {len(results)} safeguard(s) passed non-inferiority.",
        )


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
    return NonInferiorityChecker(default_margin=margin, config=config).check_single(
        champion_scores,
        challenger_scores,
        name=name,
        margin=margin,
        higher_is_better=higher_is_better,
    )


def run_safeguard_suite(
    df: pd.DataFrame,
    safeguards: Sequence[SafeguardConfig],
    *,
    default_margin: float = 0.05,
    config: ComparisonConfig | None = None,
) -> NonInferiorityReport:
    """Evaluate a list of SafeguardConfig items against df and aggregate verdicts."""
    return NonInferiorityChecker(default_margin=default_margin, config=config).run_suite(
        df, safeguards
    )
