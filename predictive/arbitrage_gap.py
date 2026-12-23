"""Arbitrage Gap: rising demand that competitors and media have not reached yet.

    gap = P(surge) * relevance * (1 - saturation)

Every part stays visible, and an unknown part is reported as unknown. A missing
saturation value must never look like an empty market.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from pathlib import Path

import numpy as np
import psycopg2
import psycopg2.extras

from etl.llm.base import LLMUnavailableError
from etl.llm.ollama_provider import OllamaProvider
from ingestion.saturation.gdelt_volume import coverage_volume, saturation_from_volume

logger = logging.getLogger(__name__)

MIN_PROBABILITY = 0.3  # do not spend lookups on topics that are not moving
REFRESH_MINUTES = 15
_GDELT_PAUSE_S = 5.5  # GDELT asks for at most one request every 5 seconds
# Unrelated short texts still score about 0.45 with bge-m3, so rescale from there.
_SIMILARITY_FLOOR, _SIMILARITY_CEILING = 0.45, 0.75


def compute_gap(
    probability: float, relevance: float | None, saturation: float | None
) -> dict[str, object]:
    """Combine the parts. gap is None when saturation is unknown."""
    unknown = [
        name for name, v in (("saturation", saturation), ("relevance", relevance)) if v is None
    ]
    gap = None
    if saturation is not None:
        gap = round(probability * (1.0 if relevance is None else relevance) * (1 - saturation), 3)
    return {
        "gap": gap,
        "demand": round(probability, 3),
        "relevance": relevance,
        "saturation": saturation,
        "unknown": unknown,
    }


def load_profile() -> dict:
    path = Path(os.environ.get("COMPANY_PROFILE_PATH", "config/company_profile.json"))
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.error("Cannot read %s: %s", path, exc)
        return {}


def refresh_saturation(results: list[dict], dsn: str | None = None, limit: int = 3) -> int:
    """Look up coverage for the strongest topics lacking a recent measurement.

    Only topic names are sent to GDELT, never post text. Returns the number measured.
    """
    if os.environ.get("SATURATION_ENABLED", "true").lower() == "false":
        return 0
    moving = [r for r in results if r["surge"]["probability"] >= MIN_PROBABILITY]
    moving.sort(key=lambda r: -r["surge"]["probability"])
    if not moving:
        return 0

    dsn = dsn or os.environ.get(
        "POSTGRES_DSN", "postgresql://trend:trend@localhost:5432/trend_arbitrage"
    )
    profile = load_profile()
    half = float(profile.get("half_saturation_volume_pct") or 0.02)
    conn = psycopg2.connect(dsn)
    try:
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT DISTINCT topic_cluster FROM saturation_snapshots
                WHERE measured_at > NOW() - (%s * INTERVAL '1 minute')
                """,
                (REFRESH_MINUTES,),
            )
            recent = {row[0] for row in cur.fetchall()}
        topics = [r["topic_cluster"] for r in moving if r["topic_cluster"] not in recent][:limit]
        if not topics:
            return 0

        relevance = _relevance(topics, str(profile.get("description") or ""))
        for i, topic in enumerate(topics):
            if i:
                time.sleep(_GDELT_PAUSE_S)
            volume = coverage_volume(topic.replace("-", " "))
            saturation = None if volume is None else saturation_from_volume(volume, half)
            details = {"volume_pct": volume, "relevance": relevance.get(topic)}
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO saturation_snapshots (topic_cluster, source, saturation, details)
                    VALUES (%s, 'gdelt', %s, %s)
                    """,
                    (topic, saturation, psycopg2.extras.Json(details)),
                )
        return len(topics)
    finally:
        conn.close()


def _relevance(topics: list[str], description: str) -> dict[str, float]:
    """Similarity of each topic to the company description, rescaled to 0-1."""
    if not description.strip():
        return {}

    async def run() -> list[list[float]]:
        async with OllamaProvider() as provider:
            return await provider.embed([description, *(t.replace("-", " ") for t in topics)])

    try:
        vectors = np.asarray(asyncio.run(run()), dtype=float)
    except (LLMUnavailableError, KeyError) as exc:
        logger.warning("Relevance unavailable: %s", exc)
        return {}
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    span = _SIMILARITY_CEILING - _SIMILARITY_FLOOR
    scores = np.clip((vectors[1:] @ vectors[0] - _SIMILARITY_FLOOR) / span, 0, 1)
    return {t: round(float(s), 3) for t, s in zip(topics, scores)}
