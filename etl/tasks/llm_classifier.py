"""Async LLM classifier — turns raw events into EnrichedSignal objects.

The provider (local Ollama or hosted Claude) is chosen by LLM_PROVIDER.

A call that fails produces classification_status="failed" and category=None. It is
never recorded as noise: that would hide an outage. Failed rows are retried by
etl.tasks.retry_failed.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone

from pydantic import ValidationError

from etl.llm import LLMProvider, LLMUnavailableError, get_provider
from etl.llm.base import parse_json
from etl.models import STATUS_FAILED, STATUS_OK, ClassificationResult, EnrichedSignal
from etl.tagging import normalize_tags

logger = logging.getLogger(__name__)

LOW_CONFIDENCE_THRESHOLD: float = 0.6
FAILURE_RATE_ALERT: float = 0.05
_OUTAGE_AFTER = 3  # consecutive unavailable errors before the rest of a batch is skipped


def _parse_classification(raw: str) -> ClassificationResult:
    return parse_json(raw, ClassificationResult)


async def classify_batch(
    events: list[dict], provider: LLMProvider | None = None
) -> list[EnrichedSignal]:
    """Classify raw event dicts concurrently, preserving order. Never raises on LLM errors."""
    if not events:
        return []

    provider = provider or get_provider()
    gate = asyncio.Semaphore(provider.max_parallel)
    consecutive_outages = 0

    async def run(event: dict) -> EnrichedSignal:
        nonlocal consecutive_outages
        async with gate:
            if consecutive_outages >= _OUTAGE_AFTER:
                return _failed(event, provider.classifier_model, "LLM unavailable, not attempted")
            try:
                result = await provider.classify(event.get("raw_text", ""))
                consecutive_outages = 0
                return _enriched(event, provider.classifier_model, result)
            except LLMUnavailableError as exc:
                consecutive_outages += 1
                return _failed(event, provider.classifier_model, str(exc))
            except (json.JSONDecodeError, ValidationError, ValueError, KeyError) as exc:
                consecutive_outages = 0
                return _failed(
                    event, provider.classifier_model, f"Unusable output: {type(exc).__name__}"
                )

    async with provider:
        results = list(await asyncio.gather(*(run(e) for e in events)))

    _log_health(results)
    return results


def classify_batch_sync(events: list[dict]) -> list[dict]:
    """Synchronous entry point for Airflow. Returns XCom-serializable dicts."""
    return [s.model_dump(mode="json") for s in asyncio.run(classify_batch(events))]


# ── private ───────────────────────────────────────────────────────────────────


def _raw_fields(event: dict) -> dict:
    return {
        "event_id": event.get("event_id", ""),
        "source": event.get("source", ""),
        "collected_at": event.get("collected_at") or datetime.now(tz=timezone.utc),
        "published_at": event.get("published_at"),
        "raw_text": event.get("raw_text") or "",
        "url": event.get("url") or "",
        "author": event.get("author") or "",
        "engagement_score": float(event.get("engagement_score") or 0.0),
        "metadata": event.get("metadata") or {},
    }


def _enriched(event: dict, model: str, result: ClassificationResult) -> EnrichedSignal:
    low = result.confidence < LOW_CONFIDENCE_THRESHOLD
    if low:
        logger.info(
            "Low-confidence signal flagged for review: event_id=%s confidence=%.2f category=%s",
            event.get("event_id"),
            result.confidence,
            result.category,
        )
    fields = result.model_dump()
    fields["topic_tags"] = normalize_tags(result.topic_tags)
    return EnrichedSignal(
        **_raw_fields(event),
        **fields,
        classification_status=STATUS_OK,
        classifier_model=model,
        low_confidence=low,
    )


def _failed(event: dict, model: str, reason: str) -> EnrichedSignal:
    logger.warning("Classification failed for event_id=%s: %s", event.get("event_id"), reason)
    return EnrichedSignal(
        **_raw_fields(event),
        classification_status=STATUS_FAILED,
        classifier_model=model,
        category=None,
        confidence=None,
        reasoning=f"Classification failed: {reason}"[:500],
        low_confidence=True,
    )


def _log_health(results: list[EnrichedSignal]) -> None:
    failed = sum(r.classification_status == STATUS_FAILED for r in results)
    noise = sum(r.category == "noise" for r in results)
    rate = failed / len(results)
    level = logging.ERROR if rate > FAILURE_RATE_ALERT else logging.INFO
    logger.log(
        level,
        "Classified %d event(s): failed=%d (%.0f%%) noise=%d",
        len(results),
        failed,
        rate * 100,
        noise,
    )
