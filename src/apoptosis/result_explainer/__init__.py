"""Plain-English LLM explanation generator for apoptosis evaluation results."""

from apoptosis.result_explainer.client import (
    ChatCompletionResult,
    LLMClient,
    LLMConfig,
    chat_completion,
    chat_completion_with_metadata,
)
from apoptosis.result_explainer.explainer import (
    ResultExplainer,
    build_explanation_prompt,
    explain_result,
    explain_result_with_model,
)

__all__ = [
    "ChatCompletionResult",
    "LLMClient",
    "LLMConfig",
    "ResultExplainer",
    "build_explanation_prompt",
    "chat_completion",
    "chat_completion_with_metadata",
    "explain_result",
    "explain_result_with_model",
]
