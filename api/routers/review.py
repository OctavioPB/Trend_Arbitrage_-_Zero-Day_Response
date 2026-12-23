"""Review queue: people label signals, and the labels measure and calibrate the model.

The queue mixes low-confidence signals with a random sample of confident ones. Without
the sample, confident mistakes would never be found. The sample and a third of the rest
are blind: the model's answer is hidden until the person has decided.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

import psycopg2.extras
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from api.auth import require_scope
from api.db import get_conn
from etl.calibration import review_threshold

router = APIRouter(prefix="/review", tags=["review"])

_DEFAULT_CUTOFF = 0.6
Category = Literal["opportunity", "threat", "noise"]

# Derived from the event id, so the server can recompute it when the label arrives.
_HASH = "(('x' || substr(md5(event_id::text), 1, 6))::bit(24)::int)"
_IS_BLIND = f"(confidence >= %(cutoff)s OR {_HASH} %% 3 = 0)"


class ReviewItem(BaseModel):
    event_id: str
    source: str
    collected_at: datetime
    raw_text: str
    url: str
    blind: bool
    suggested_category: Category | None
    confidence: float | None


class ReviewQueue(BaseModel):
    items: list[ReviewItem]
    labeled_total: int


class LabelRequest(BaseModel):
    category: Category


class LabelResult(BaseModel):
    category: Category
    suggested_category: Category
    agreed: bool


@router.get("", response_model=ReviewQueue)
def review_queue(
    limit: int = Query(default=20, ge=1, le=100),
    subject: str = Depends(require_scope("read:signals")),
) -> ReviewQueue:
    """Recent classified signals this person has not labeled yet."""
    with get_conn() as conn, conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            f"""
            SELECT event_id::text, source, collected_at, raw_text, url, category,
                   confidence::float, {_IS_BLIND} AS blind
            FROM enriched_signals e
            WHERE classification_status = 'ok' AND duplicate_of IS NULL
              AND confidence IS NOT NULL AND COALESCE(raw_text, '') <> ''
              AND collected_at > NOW() - INTERVAL '7 days'
              AND (confidence < %(cutoff)s OR {_HASH} %% 20 = 0)
              AND NOT EXISTS (
                  SELECT 1 FROM signal_labels l
                  WHERE l.event_id = e.event_id AND l.labeler = %(subject)s)
            ORDER BY {_HASH}
            LIMIT %(limit)s
            """,
            {
                "subject": subject,
                "limit": limit,
                "cutoff": review_threshold(_DEFAULT_CUTOFF),
            },
        )
        rows = cur.fetchall()
        cur.execute("SELECT COUNT(*) AS n FROM signal_labels")
        total = cur.fetchone()["n"]
    items = [
        ReviewItem(
            event_id=r["event_id"],
            source=r["source"],
            collected_at=r["collected_at"],
            raw_text=r["raw_text"],
            url=r["url"] or "",
            blind=r["blind"],
            suggested_category=None if r["blind"] else r["category"],
            confidence=None if r["blind"] else r["confidence"],
        )
        for r in rows
    ]
    return ReviewQueue(items=items, labeled_total=total)


@router.post("/{event_id}", response_model=LabelResult)
def save_label(
    event_id: str,
    body: LabelRequest,
    subject: str = Depends(require_scope("write:alerts")),
) -> LabelResult:
    """Store a person's decision. The classification itself is left unchanged."""
    with get_conn() as conn, conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            f"""
            INSERT INTO signal_labels
                (event_id, labeler, category, suggested_category, suggested_by, blind)
            SELECT event_id, %(subject)s, %(category)s, category, classifier_model, {_IS_BLIND}
            FROM enriched_signals
            WHERE event_id::text = %(event_id)s AND classification_status = 'ok'
              AND category IS NOT NULL AND confidence IS NOT NULL
            ON CONFLICT (event_id, labeler) DO NOTHING
            RETURNING suggested_category
            """,
            {
                "subject": subject,
                "category": body.category,
                "event_id": event_id,
                "cutoff": review_threshold(_DEFAULT_CUTOFF),
            },
        )
        row = cur.fetchone()
        conn.commit()
    if row is None:
        raise HTTPException(status_code=404, detail="Signal not found or already labeled")
    return LabelResult(
        category=body.category,
        suggested_category=row["suggested_category"],
        agreed=row["suggested_category"] == body.category,
    )
