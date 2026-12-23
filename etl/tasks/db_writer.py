"""DB writer — stores enriched signals in PostgreSQL.

Before writing it marks near-duplicates and assigns topic clusters, in the same
transaction. An existing row is only overwritten when its classification had failed.
"""

import logging
import os
from datetime import datetime, timezone
from typing import Any

import psycopg2
import psycopg2.extras

from etl.calibration import apply_calibration, load_calibration
from etl.tagging import normalize_tags
from etl.tasks.near_duplicates import load_recent_signatures, mark_duplicates
from etl.tasks.topic_assigner import assign_topics

logger = logging.getLogger(__name__)

_COLUMNS = (
    "event_id", "source", "collected_at", "published_at", "enriched_at",
    "category", "confidence", "calibrated_confidence", "topic_tags", "sentiment", "urgency",
    "sentiment_target", "intent_stage", "engagement_score", "raw_text", "url",
    "author", "reasoning", "classification_status", "classifier_model",
    "topic_cluster", "duplicate_of", "minhash",
)  # fmt: skip

_INSERT_SQL = f"""
    INSERT INTO enriched_signals ({", ".join(_COLUMNS)})
    VALUES %s
    ON CONFLICT (event_id) DO UPDATE SET
        {", ".join(f"{c} = EXCLUDED.{c}" for c in _COLUMNS if c not in ("event_id", "collected_at"))},
        classification_attempts = enriched_signals.classification_attempts + 1
    WHERE enriched_signals.classification_status = 'failed'
"""


def write_enriched_signals(enriched_dicts: list[dict]) -> int:
    """Insert enriched signal dicts, updating rows whose classification had failed.

    The dicts are updated in place with topic_cluster, duplicate_of and minhash, so
    callers can publish exactly what was stored.

    Returns:
        Number of rows submitted.
    """
    if not enriched_dicts:
        return 0

    dsn = os.environ.get("POSTGRES_DSN", "postgresql://trend:trend@localhost:5432/trend_arbitrage")
    for d in enriched_dicts:
        d["topic_tags"] = normalize_tags(d.get("topic_tags"))
    _calibrate(enriched_dicts)

    conn = psycopg2.connect(dsn)
    try:
        with conn:
            ordered = sorted(enriched_dicts, key=lambda d: str(d.get("collected_at")))
            mark_duplicates(ordered, load_recent_signatures(conn))
            assign_topics(conn, enriched_dicts)
            rows = [_to_row(d) for d in enriched_dicts]
            with conn.cursor() as cur:
                psycopg2.extras.execute_values(cur, _INSERT_SQL, rows, page_size=100)
    finally:
        conn.close()

    logger.info("Submitted %d enriched signals to DB", len(rows))
    return len(rows)


# ── private ───────────────────────────────────────────────────────────────────


def _calibrate(signals: list[dict]) -> None:
    loaded = {m: load_calibration(m) for m in {s.get("classifier_model") or "" for s in signals}}
    for s in signals:
        curve = loaded[s.get("classifier_model") or ""]
        if curve and s.get("confidence") is not None:
            s["calibrated_confidence"] = round(apply_calibration(s["confidence"], curve), 3)


def _to_row(d: dict) -> tuple[Any, ...]:
    """Map an enriched signal dict to _COLUMNS order."""
    confidence = d.get("confidence")
    values = {
        **{c: d.get(c) for c in _COLUMNS},
        "collected_at": _ensure_tz(d.get("collected_at")),
        "published_at": _ensure_tz(d.get("published_at")),
        "enriched_at": _ensure_tz(d.get("enriched_at")) or datetime.now(tz=timezone.utc),
        "confidence": None if confidence is None else float(confidence),
        "topic_tags": d.get("topic_tags") or [],
        "engagement_score": float(d.get("engagement_score") or 0.0),
        # PostgreSQL text cannot contain NUL bytes, which scraped pages sometimes do.
        "raw_text": (d.get("raw_text") or "").replace("\x00", ""),
        "classification_status": d.get("classification_status") or "ok",
    }
    return tuple(values[c] for c in _COLUMNS)


def _ensure_tz(value: Any) -> datetime | None:
    """Normalize to a timezone-aware datetime; accept str or datetime."""
    if not value:
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return None
