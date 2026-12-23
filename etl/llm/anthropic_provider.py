"""Hosted Claude models. Off by default: selecting this sends post text to Anthropic."""

from __future__ import annotations

import logging
import os

import anthropic
from pydantic import BaseModel
from tenacity import (
    before_sleep_log,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from etl.llm.base import LLMProvider, LLMUnavailableError, strict_schema

logger = logging.getLogger(__name__)


class AnthropicProvider(LLMProvider):
    def __init__(self, client: anthropic.AsyncAnthropic | None = None) -> None:
        self.classifier_model = os.environ.get("LLM_MODEL", "claude-haiku-5-5")
        self.verifier_model = os.environ.get("LLM_VERIFIER_MODEL_ANTHROPIC", "claude-sonnet-5-6")
        self.max_parallel = 20
        self._max_tokens = int(os.environ.get("LLM_MAX_TOKENS", "512"))
        self._client = client or anthropic.AsyncAnthropic()

    async def complete_json(
        self, model: str, system: str, user: str, schema: type[BaseModel]
    ) -> str:
        try:
            response = await self._create(model, system, user, schema)
        except anthropic.APIError as exc:
            raise LLMUnavailableError(f"Anthropic {type(exc).__name__}: {exc}") from exc
        text = next((b.text for b in response.content if getattr(b, "text", None)), None)
        if text is None:
            raise ValueError("Anthropic response contained no text")
        return text

    @retry(
        stop=stop_after_attempt(5),
        wait=wait_exponential(multiplier=2, min=4, max=60),
        retry=retry_if_exception_type(anthropic.RateLimitError),
        before_sleep=before_sleep_log(logger, logging.WARNING),
        reraise=True,
    )
    async def _create(self, model: str, system: str, user: str, schema: type[BaseModel]):
        return await self._client.messages.create(
            model=model,
            max_tokens=self._max_tokens,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": user}],
            extra_body={
                "output_config": {
                    "format": {"type": "json_schema", "schema": strict_schema(schema)}
                }
            },
        )
