"""Deprecated shim: use recommendation_core.llm_explainer directly."""

from recommendation_core.llm_explainer import (
    LLMExplainResult,
    LLMExplainerBase,
    MockLLMExplainer,
    OpenAICompatExplainer,
    get_llm_explainer,
)

__all__ = [
    "LLMExplainResult",
    "LLMExplainerBase",
    "MockLLMExplainer",
    "OpenAICompatExplainer",
    "get_llm_explainer",
]
