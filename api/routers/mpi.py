"""MPI router — current MPI heat map grid (topic clusters × 5-min time buckets)."""

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query

from api.auth import require_scope
from api.db import get_conn
from api.schemas.models import MPICell, MPIGridResponse
from predictive.detection import load_mpi_grid

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/mpi", tags=["mpi"])


@router.get("", response_model=MPIGridResponse)
def get_mpi_grid(
    window_minutes: int = Query(default=60, ge=5, le=1440),
    _subject: str = Depends(require_scope("read:signals")),
) -> MPIGridResponse:
    now = datetime.now(tz=timezone.utc)
    cells = _build_mpi_grid(window_minutes, now)

    topic_clusters = sorted({c.topic_cluster for c in cells})
    time_buckets = sorted({c.time_bucket for c in cells})

    return MPIGridResponse(
        computed_at=now,
        window_minutes=window_minutes,
        cells=cells,
        topic_clusters=topic_clusters,
        time_buckets=time_buckets,
    )


def build_mpi_grid_dict(window_minutes: int = 60) -> dict:
    """Build the MPI grid and return a JSON-serializable dict.

    Used by the WebSocket endpoint (called via asyncio.to_thread).
    """
    now = datetime.now(tz=timezone.utc)
    response = MPIGridResponse(
        computed_at=now,
        window_minutes=window_minutes,
        cells=_build_mpi_grid(window_minutes, now),
        topic_clusters=[],
        time_buckets=[],
    )
    # Populate derived fields
    response = MPIGridResponse(
        computed_at=now,
        window_minutes=window_minutes,
        cells=response.cells,
        topic_clusters=sorted({c.topic_cluster for c in response.cells}),
        time_buckets=sorted({c.time_bucket for c in response.cells}),
    )
    return response.model_dump(mode="json")


# ── private ───────────────────────────────────────────────────────────────────


def _build_mpi_grid(window_minutes: int, now: datetime) -> list[MPICell]:
    """The same MPI that detection compares with the threshold, slot by slot."""
    with get_conn() as conn:
        return [MPICell(**cell) for cell in load_mpi_grid(conn, now, window_minutes)]
