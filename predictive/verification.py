"""Second opinion from the stronger model before a Golden Record is acted on."""

from __future__ import annotations

import asyncio
import logging
import os

from etl.llm import LLMProvider, LLMUnavailableError, get_provider
from etl.models import VerificationResult

logger = logging.getLogger(__name__)

VERIFIED, REJECTED, UNVERIFIED = "verified", "rejected", "unverified"


def verify(
    topic: str, signals: list[dict], provider: LLMProvider | None = None
) -> tuple[str, VerificationResult | None]:
    """Return (status, result). Never raises: any failure means "unverified".

    An unverified Golden Record is still created, but it cannot trigger spending.
    """
    if os.environ.get("VERIFY_GOLDEN_RECORDS", "true").lower() == "false" or not signals:
        return UNVERIFIED, None

    async def run() -> VerificationResult:
        async with provider or get_provider() as p:
            return await p.verify_cluster(topic, signals)

    try:
        result = asyncio.run(run())
    except (LLMUnavailableError, ValueError, KeyError) as exc:
        logger.error("Verification unavailable for cluster=%r: %s", topic, exc)
        return UNVERIFIED, None

    if result.verdict in ("not_actionable", "manipulated"):
        return REJECTED, result
    # A verdict that cites no real post is not evidence.
    return (VERIFIED if result.supporting_signals else UNVERIFIED), result
