"""Test doubles shared by unit and integration tests."""

from __future__ import annotations

import json
from collections.abc import Callable

from pydantic import BaseModel

from etl.llm.base import LLMProvider


class FakeProvider(LLMProvider):
    """Answers from a function instead of a model.

    answer(schema_name, user_text) returns a dict or raw string, or raises.
    """

    classifier_model = "fake-classifier"
    verifier_model = "fake-verifier"
    max_parallel = 2

    def __init__(self, answer: Callable[[str, str], object]) -> None:
        self.answer = answer
        self.calls: list[tuple[str, str]] = []

    async def complete_json(
        self, model: str, system: str, user: str, schema: type[BaseModel]
    ) -> str:
        self.calls.append((model, user))
        out = self.answer(schema.__name__, user)
        return out if isinstance(out, str) else json.dumps(out)


def classification(**overrides: object) -> dict:
    return {
        "category": "opportunity",
        "confidence": 0.87,
        "topic_tags": ["AI", "Investment Trends"],
        "sentiment": "positive",
        "urgency": "high",
        "sentiment_target": "category",
        "intent_stage": "none",
        "reasoning": "Strong demand signal in the text.",
        **overrides,
    }


def verification(**overrides: object) -> dict:
    return {
        "verdict": "opportunity",
        "display_name": "Test topic",
        "summary": "People want it.",
        "supporting_signals": [1, 2],
        **overrides,
    }
