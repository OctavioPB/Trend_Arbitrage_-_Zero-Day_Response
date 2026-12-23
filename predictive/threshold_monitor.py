"""Entry points used by the Airflow DAG. The logic lives in predictive.detection."""

from __future__ import annotations

import os

from predictive.detection import evaluate_clusters

SIGNAL_WINDOW_MINUTES: int = int(os.environ.get("SIGNAL_WINDOW_MINUTES", "60"))


def compute_all_mpi(
    window_minutes: int = SIGNAL_WINDOW_MINUTES, dsn: str | None = None
) -> list[dict]:
    """Evaluate every active cluster, whether or not it triggered."""
    return evaluate_clusters(dsn=dsn, window_minutes=window_minutes)


def get_triggered_clusters(
    window_minutes: int = SIGNAL_WINDOW_MINUTES, dsn: str | None = None
) -> list[dict]:
    """Return only clusters for which the active detector raised an alert."""
    return [r for r in compute_all_mpi(window_minutes, dsn) if r["alert"]]
