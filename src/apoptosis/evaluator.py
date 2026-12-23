"""Backward-compatible re-exports; see apoptosis.evaluation."""

from apoptosis.evaluation import EvaluationReport, evaluate_from_config, summarize_plan

__all__ = [
    "EvaluationReport",
    "evaluate_from_config",
    "summarize_plan",
]
