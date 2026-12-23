"""Unit tests for the LLM classifier. No real model is called."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from unittest.mock import patch

import pytest
from pydantic import ValidationError

from etl.llm.base import LLMUnavailableError
from etl.tasks.llm_classifier import (
    LOW_CONFIDENCE_THRESHOLD,
    _parse_classification,
    classify_batch,
    classify_batch_sync,
)
from tests.fakes import FakeProvider, classification


def _event(event_id: str = "evt-001", text: str = "some trend content") -> dict:
    return {
        "event_id": event_id,
        "source": "reddit",
        "collected_at": datetime.now(tz=timezone.utc).isoformat(),
        "published_at": "2026-05-01T10:00:00+00:00",
        "raw_text": text,
        "url": "https://reddit.com/r/technology/comments/abc/test",
        "author": "testuser",
        "engagement_score": 500.0,
        "metadata": {"subreddit": "technology"},
    }


def _always(answer: object) -> FakeProvider:
    return FakeProvider(lambda _schema, _user: answer)


class TestParseClassification:
    def test_valid_json_returns_result(self) -> None:
        result = _parse_classification(json.dumps(classification()))
        assert result.category == "opportunity"
        assert result.confidence == pytest.approx(0.87)

    @pytest.mark.parametrize("fence", ["```json\n{}\n```", "```\n{}\n```"])
    def test_strips_code_fence(self, fence: str) -> None:
        wrapped = fence.replace("{}", json.dumps(classification()))
        assert _parse_classification(wrapped).category == "opportunity"

    def test_invalid_json_raises_decode_error(self) -> None:
        with pytest.raises(json.JSONDecodeError):
            _parse_classification("this is not json")

    @pytest.mark.parametrize(
        "bad", [{"category": "unknown"}, {"confidence": 1.5}, {"sentiment": "mixed"}]
    )
    def test_invalid_values_raise(self, bad: dict) -> None:
        with pytest.raises(ValidationError):
            _parse_classification(json.dumps(classification(**bad)))


class TestClassifyBatch:
    async def test_happy_path_preserves_event_and_normalizes_tags(self) -> None:
        (signal,) = await classify_batch([_event(text="specific content")], _always(classification()))
        assert signal.classification_status == "ok"
        assert signal.category == "opportunity"
        assert signal.classifier_model == "fake-classifier"
        assert signal.topic_tags == ["ai", "investment-trends"]
        assert signal.raw_text == "specific content"
        assert signal.author == "testuser"
        assert signal.published_at is not None

    @pytest.mark.parametrize(
        "bad", ["I cannot classify this.", '{"result": "opportunity"}', '{"category":']
    )
    async def test_unusable_output_is_failed_not_noise(self, bad: str) -> None:
        (signal,) = await classify_batch([_event()], _always(bad))
        assert signal.classification_status == "failed"
        assert signal.category is None
        assert signal.low_confidence is True

    async def test_one_failure_does_not_affect_others(self) -> None:
        provider = FakeProvider(
            lambda _s, user: "broken" if "bad" in user else classification()
        )
        out = await classify_batch([_event("a"), _event("b", "bad"), _event("c")], provider)
        assert [s.classification_status for s in out] == ["ok", "failed", "ok"]
        assert [s.event_id for s in out] == ["a", "b", "c"]

    async def test_outage_stops_calling_and_loses_nothing(self) -> None:
        def down(_schema: str, _user: str) -> object:
            raise LLMUnavailableError("connection refused")

        provider = FakeProvider(down)
        out = await classify_batch([_event(str(i)) for i in range(50)], provider)
        assert len(out) == 50
        assert all(s.classification_status == "failed" and s.category is None for s in out)
        assert len(provider.calls) < 10

    async def test_confidence_flag(self) -> None:
        low = _always(classification(confidence=LOW_CONFIDENCE_THRESHOLD - 0.1))
        high = _always(classification(confidence=0.95))
        assert (await classify_batch([_event()], low))[0].low_confidence is True
        assert (await classify_batch([_event()], high))[0].low_confidence is False

    async def test_empty_input_returns_empty(self) -> None:
        assert await classify_batch([]) == []

    def test_sync_wrapper_returns_json_serializable_dicts(self) -> None:
        with patch(
            "etl.tasks.llm_classifier.get_provider", return_value=_always(classification())
        ):
            results = classify_batch_sync([_event()])
        json.dumps(results[0])
        assert results[0]["category"] == "opportunity"
