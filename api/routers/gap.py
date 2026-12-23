"""Arbitrage Gap router: rising demand compared with how crowded each topic already is.

Only topics evaluated in the last 15 minutes are returned. This is advisory: it never
triggers an action.
"""

from __future__ import annotations

from datetime import datetime

import psycopg2.extras
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from api.auth import require_scope
from api.db import get_conn
from predictive.arbitrage_gap import compute_gap

router = APIRouter(prefix="/gap", tags=["gap"])


class GapItem(BaseModel):
    topic_cluster: str
    gap: float | None
    demand: float
    relevance: float | None
    saturation: float | None
    unknown: list[str]
    decided_at: datetime
    saturation_measured_at: datetime | None


class GapResponse(BaseModel):
    items: list[GapItem]


_SQL = """
    WITH latest AS (
        SELECT DISTINCT ON (topic_cluster) topic_cluster, decided_at,
               (details -> 'surge' ->> 'probability')::float AS probability
        FROM detector_decisions
        WHERE detector = 'cusum' AND decided_at > NOW() - INTERVAL '15 minutes'
        ORDER BY topic_cluster, decided_at DESC
    )
    SELECT l.*, s.saturation, s.measured_at, (s.details ->> 'relevance')::float AS relevance
    FROM latest l
    LEFT JOIN LATERAL (
        SELECT * FROM saturation_snapshots
        WHERE topic_cluster = l.topic_cluster AND saturation IS NOT NULL
          AND measured_at > NOW() - INTERVAL '60 minutes'
        ORDER BY measured_at DESC LIMIT 1
    ) s ON TRUE
    ORDER BY l.probability DESC
    LIMIT 30
"""


@router.get("", response_model=GapResponse)
def list_gaps(_subject: str = Depends(require_scope("read:signals"))) -> GapResponse:
    """Current topics, largest known gap first. Unknown parts are listed, never guessed."""
    with get_conn() as conn, conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(_SQL)
        rows = cur.fetchall()
    items = [
        GapItem(
            topic_cluster=r["topic_cluster"],
            decided_at=r["decided_at"],
            saturation_measured_at=r["measured_at"],
            **compute_gap(r["probability"], r["relevance"], r["saturation"]),
        )
        for r in rows
    ]
    items.sort(key=lambda i: (i.gap is None, -(i.gap or 0), -i.demand))
    return GapResponse(items=items)
