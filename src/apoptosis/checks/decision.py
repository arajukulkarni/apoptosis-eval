"""Gate decision rules that turn statistical summaries into SHIP / DO NOT SHIP verdicts."""

from __future__ import annotations

from apoptosis.models import ComparisonConfig, GateVerdict


def decide_superiority_verdict(
    *,
    mean_diff: float,
    p_value: float,
    cohens_dz: float,
    significant: bool,
    cfg: ComparisonConfig,
) -> tuple[GateVerdict, str]:
    """Determine Go/No-Go verdict and human-readable explanation for superiority checks."""
    if not significant:
        return (
            GateVerdict.DO_NOT_SHIP,
            f"No statistically significant difference (p={p_value:.4f}, alpha={cfg.alpha}).",
        )
    if mean_diff == 0.0:
        return (
            GateVerdict.DO_NOT_SHIP,
            f"Challenger tied Champion (mean_diff=0.0000, p={p_value:.4f}).",
        )
    if mean_diff < 0.0:
        return (
            GateVerdict.DO_NOT_SHIP,
            f"Challenger regressed vs. Champion (mean_diff={mean_diff:.4f}, p={p_value:.4f}).",
        )
    if mean_diff < cfg.min_mean_diff:
        return (
            GateVerdict.DO_NOT_SHIP,
            f"Mean improvement ({mean_diff:.4f}) is below min_mean_diff ({cfg.min_mean_diff}).",
        )
    if cohens_dz < cfg.min_effect_size:
        return (
            GateVerdict.DO_NOT_SHIP,
            f"Effect size (dz={cohens_dz:.4f}) is below min_effect_size ({cfg.min_effect_size}).",
        )
    return (
        GateVerdict.SHIP,
        f"Challenger significantly outperforms Champion "
        f"(mean_diff={mean_diff:+.4f}, p={p_value:.4f}, dz={cohens_dz:.4f}).",
    )
