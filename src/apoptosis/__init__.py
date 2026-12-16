"""apoptosis: Automated release-gating engine (SHIP vs. DO NOT SHIP)."""

from apoptosis.models import ComparisonConfig, ComparisonResult, GateVerdict
from apoptosis.stats import (
    compare_paired_scores,
    compare_with_human_annotations,
    default_exact_match_scorer,
)

__all__ = [
    "ComparisonConfig",
    "ComparisonResult",
    "GateVerdict",
    "compare_paired_scores",
    "compare_with_human_annotations",
    "default_exact_match_scorer",
]
