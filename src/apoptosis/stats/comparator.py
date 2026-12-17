"""Backward-compatible re-exports; see apoptosis.checks.paired and apoptosis.stats."""

from apoptosis.checks.paired import (
    compare_paired_scores,
    compare_with_human_annotations,
    default_exact_match_scorer,
)

__all__ = [
    "compare_paired_scores",
    "compare_with_human_annotations",
    "default_exact_match_scorer",
]
