"""Reload signals whose classification failed, so an LLM outage loses nothing."""

from __future__ import annotations

import logging
import os

import psycopg2
import psycopg2.extras

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 6
_SQL = """
    SELECT event_id::text, source, collected_at, published_at, raw_text, url, author,
           engagement_score::float AS engagement_score
    FROM enriched_signals
    WHERE classification_status = 'failed'
      AND classification_attempts < %s
      AND collected_at >= NOW() - INTERVAL '24 hours'
      AND enriched_at <= NOW() - (LEAST(classification_attempts, 5) * INTERVAL '1 minute')
    ORDER BY collected_at DESC
    LIMIT %s
"""


def load_failed_events(limit: int = 50, dsn: str | None = None) -> list[dict]:
    """Return raw event dicts to classify again, newest first.

    Waits longer after each attempt and stops after MAX_ATTEMPTS, so text the model
    can never handle does not block the queue.
    """
    dsn = dsn or os.environ.get(
        "POSTGRES_DSN", "postgresql://trend:trend@localhost:5432/trend_arbitrage"
    )
    try:
        with psycopg2.connect(dsn) as conn:
            with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(_SQL, (MAX_ATTEMPTS, limit))
                rows = [dict(r) for r in cur.fetchall()]
    except psycopg2.OperationalError as exc:
        logger.error("DB unavailable while loading failed signals: %s", exc)
        return []
    for row in rows:
        for key in ("collected_at", "published_at"):
            row[key] = row[key].isoformat() if row[key] else None
    if rows:
        logger.info("Retrying classification of %d failed signal(s)", len(rows))
    return rows
