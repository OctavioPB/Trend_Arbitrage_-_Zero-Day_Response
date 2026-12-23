from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

STATUS_OK = "ok"
STATUS_FAILED = "failed"


class ClassificationResult(BaseModel):
    """Output schema returned by the LLM classifier for a single signal."""

    category: Literal["opportunity", "threat", "noise"]
    confidence: float = Field(ge=0.0, le=1.0)
    topic_tags: list[str] = Field(default_factory=list)
    sentiment: Literal["positive", "negative", "neutral"]
    urgency: Literal["low", "medium", "high"]
    sentiment_target: Literal["own_brand", "competitor", "category", "none"] = "none"
    intent_stage: Literal["none", "complaining", "comparing", "ready_to_switch"] = "none"
    reasoning: str


class VerificationResult(BaseModel):
    """Second opinion on a whole cluster, requested before a Golden Record is acted on."""

    verdict: Literal["opportunity", "threat", "not_actionable", "manipulated"]
    display_name: str = Field(max_length=80)
    summary: str
    supporting_signals: list[int] = Field(
        default_factory=list, description="Numbers of the posts that support the verdict"
    )


class EnrichedSignal(BaseModel):
    """Combined raw event + classification result, ready for DB write.

    classification_status == "failed" means the LLM gave no usable answer. Such a
    signal has category None. It is never reported as noise, and it is retried.
    """

    # Raw event fields
    event_id: str
    source: str
    collected_at: datetime
    published_at: datetime | None = None
    raw_text: str
    url: str
    author: str
    engagement_score: float
    metadata: dict[str, Any] = Field(default_factory=dict)

    # Classification fields
    classification_status: Literal["ok", "failed"] = "ok"
    classifier_model: str = ""
    category: str | None
    confidence: float | None
    topic_tags: list[str] = Field(default_factory=list)
    sentiment: str | None = None
    urgency: str | None = None
    sentiment_target: str | None = None
    intent_stage: str | None = None
    reasoning: str
    low_confidence: bool  # True when confidence < 0.6 or classification failed

    # Set after classification (clustering, de-duplication)
    topic_cluster: str | None = None
    duplicate_of: str | None = None
    minhash: list[int] | None = None

    enriched_at: datetime = Field(default_factory=lambda: datetime.now(tz=timezone.utc))

    @field_validator("published_at", mode="before")
    @classmethod
    def _blank_is_none(cls, value: Any) -> Any:
        return value or None
