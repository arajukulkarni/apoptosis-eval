"""Config-driven evaluation orchestrator pulling tests from apoptosis.checks."""

from apoptosis.evaluation.runner import (
    EvaluationReport,
    EvaluationRunner,
    evaluate,
    evaluate_from_config,
    summarize_plan,
)
from apoptosis.evaluation.scoring import score_model_column, score_pairwise_human

__all__ = [
    "EvaluationReport",
    "EvaluationRunner",
    "evaluate",
    "evaluate_from_config",
    "score_model_column",
    "score_pairwise_human",
    "summarize_plan",
]
