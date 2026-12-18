"""Plain-English LLM explanation generator for apoptosis evaluation results."""

from apoptosis.result_explainer.client import LLMConfig, chat_completion
from apoptosis.result_explainer.explainer import build_explanation_prompt, explain_result

__all__ = [
    "LLMConfig",
    "build_explanation_prompt",
    "chat_completion",
    "explain_result",
]
