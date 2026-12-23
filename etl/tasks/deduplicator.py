"""Deduplicator — drops raw events that repeat or already exist in enriched_signals."""

import logging
import os

import psycopg2
import psycopg2.extras

logger = logging.getLogger(__name__)


def filter_new_events(events: list[dict]) -> list[dict]:
    """Return the first copy of each event that is not yet in enriched_signals.

    Uses a single batch query rather than one query per event.
    """
    if not events:
        return []

    event_ids = [e["event_id"] for e in events]
    existing = _query_existing_ids(event_ids)

    # dict keeps one entry per id; reversed so that the first copy wins.
    unique = {e["event_id"]: e for e in reversed(events)}
    new_events = [e for i, e in reversed(unique.items()) if i not in existing]

    duplicates = len(events) - len(new_events)
    if duplicates:
        logger.info(
            "Skipped %d of %d events (repeated or already in DB)",
            duplicates,
            len(events),
        )

    return new_events


def _query_existing_ids(event_ids: list[str]) -> set[str]:
    dsn = os.environ.get("POSTGRES_DSN", "postgresql://trend:trend@localhost:5432/trend_arbitrage")
    try:
        with psycopg2.connect(dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT event_id::text FROM enriched_signals WHERE event_id = ANY(%s::uuid[])",
                    (event_ids,),
                )
                rows = cur.fetchall()
        return {row[0] for row in rows}
    except psycopg2.OperationalError as exc:
        logger.error("DB unavailable during dedup check — skipping dedup: %s", exc)
        return set()
