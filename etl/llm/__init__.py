"""LLM providers. Select one with LLM_PROVIDER=ollama (default, local) or anthropic."""

from __future__ import annotations

import os

from etl.llm.base import LLMProvider, LLMUnavailableError

__all__ = ["LLMProvider", "LLMUnavailableError", "get_provider"]


def get_provider(name: str | None = None) -> LLMProvider:
    """Build the configured provider. Reads the environment on every call."""
    selected = (name or os.environ.get("LLM_PROVIDER", "ollama")).lower()
    if selected == "ollama":
        from etl.llm.ollama_provider import OllamaProvider

        return OllamaProvider()
    if selected == "anthropic":
        from etl.llm.anthropic_provider import AnthropicProvider

        return AnthropicProvider()
    raise ValueError(f"Unknown LLM_PROVIDER {selected!r}: use 'ollama' or 'anthropic'")
