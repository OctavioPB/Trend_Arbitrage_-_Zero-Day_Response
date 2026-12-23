"""Single detection path shared by batch, streaming and replay.

evaluate_snapshot() is a pure function of the data, so the same signals always give
the same decision in every mode. evaluate_clusters() feeds it from PostgreSQL.

Both detectors always run. DETECTOR selects which one may raise alerts; the other
stays in shadow mode, and its decisions are only logged.

    DETECTOR=mpi    MPI >= MPI_THRESHOLD (default until replay favours CUSUM)
    DETECTOR=cusum  statistical surge detector
"""

from __future__ import annotations

import logging
import os
from collections import defaultdict
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

import numpy as np
import psycopg2
import psycopg2.extras

from etl.tagging import UNTAGGED, primary_topic
from predictive.baseline import History, baseline_period, hour_index
from predictive.evidence import summarize
from predictive.mpi_archiver import get_baseline
from predictive.mpi_calculator import MPIResult, calculate_mpi, load_source_weights, load_weights
from predictive.surge_detector import (
    VERSION,
    DetectorConfig,
    cusum,
    load_config,
    surge_probability,
)

logger = logging.getLogger(__name__)

MIN_SIGNALS_FOR_CLUSTER = 3
_DSN_DEFAULT = "postgresql://trend:trend@localhost:5432/trend_arbitrage"

# When an event happened. Publication time is used when known, but never a time later
# than collection, because feeds sometimes carry dates in the future.
EVENT_TIME_SQL = "LEAST(COALESCE(published_at, collected_at), collected_at)"
CLUSTER_SQL = "COALESCE(topic_cluster, topic_tags[1])"


def active_detector() -> str:
    name = os.environ.get("DETECTOR", "mpi").lower()
    if name not in ("mpi", "cusum"):
        logger.error("Unknown DETECTOR=%r — using 'mpi'", name)
        return "mpi"
    return name


def mpi_threshold() -> float:
    return float(os.environ.get("MPI_THRESHOLD", "0.72"))


def evaluate_snapshot(
    signals: list[dict],
    history: History,
    now: datetime,
    config: DetectorConfig,
    mpi_baseline: Callable[[str], float],
    window_minutes: int = 60,
    detector: str = "mpi",
    threshold: float = 0.72,
) -> list[dict]:
    """Evaluate every active cluster at time now.

    Args:
        signals:      Opportunity and threat signals from the lookback period, each with
                      event_time, topic_cluster, category and duplicate_of.
        history:      Hourly counts already limited to the baseline period.
        mpi_baseline: Returns the historical window average used by the MPI.

    Returns:
        One JSON-serializable dict per cluster with at least 3 distinct signals in the
        window, or an active surge.
    """
    weights, source_weights = load_weights(), load_source_weights()
    cycle = history.daily_cycle()
    bin_size = timedelta(minutes=config.bin_minutes)
    start = now - bin_size * config.bins
    bin_starts = [start + bin_size * i for i in range(config.bins)]
    recent = max(1, config.alert_recency_minutes // config.bin_minutes)
    window_start = now - timedelta(minutes=window_minutes)

    grouped: dict[str, list[dict]] = defaultdict(list)
    for s in signals:
        key = primary_topic(s)
        if key != UNTAGGED and start < s["event_time"] <= now:
            grouped[key].append(s)

    results = []
    for topic, items in sorted(grouped.items()):
        window = [s for s in items if s["event_time"] >= window_start]
        originals = [s for s in window if not s.get("duplicate_of")]
        if len(originals) < MIN_SIGNALS_FOR_CLUSTER:
            continue

        counts = np.zeros(config.bins)
        for s in items:
            if not s.get("duplicate_of"):
                position = int((s["event_time"] - start) / bin_size)
                counts[min(position, config.bins - 1)] += 1
        base = history.baseline(topic, config, cycle)
        expected = np.array(base.expected_per_bin(bin_starts, config.bin_minutes))
        expected *= 1 + config.drift_allowance * base.drift
        evidence_path, alerts = cusum(counts, expected, config.surge_factor, config.threshold)
        peak = float(evidence_path[-recent:].max())
        surge = {
            "alert": bool(alerts[-recent:].any()) and len(originals) >= config.min_signals,
            "evidence": round(peak, 3),
            "threshold": config.threshold,
            "probability": round(surge_probability(peak, config.threshold), 3),
            "baseline_per_hour": round(base.rate_per_hour, 3),
            "drift": round(base.drift, 3),
            "history_hours": base.history_hours,
        }

        mpi = _mpi(
            originals, topic, mpi_baseline(topic), window_minutes, now, weights, source_weights
        ).model_dump(mode="json")
        mpi_alert = mpi["mpi_score"] >= threshold
        results.append(
            {
                **mpi,
                "window_minutes": window_minutes,
                "detector": detector,
                "alert": surge["alert"] if detector == "cusum" else mpi_alert,
                "mpi_alert": mpi_alert,
                "mpi_threshold": threshold,
                "surge": surge,
                "evidence": summarize(window),
            }
        )
    return results


def mpi_grid(
    signals: list[dict],
    now: datetime,
    mpi_baseline: Callable[[str], float],
    display_minutes: int = 60,
    window_minutes: int = 60,
) -> list[dict]:
    """MPI of every topic at the end of each 5-minute slot, for the heat map.

    The current slot is evaluated at now, so its score is the one evaluate_snapshot()
    compares with the threshold. A score is None when the window holds fewer than
    MIN_SIGNALS_FOR_CLUSTER signals, because detection does not evaluate it either.

    Args:
        signals: As in evaluate_snapshot(), covering display_minutes + window_minutes.
    """
    weights, source_weights = load_weights(), load_source_weights()
    slot = timedelta(minutes=5)
    display_start = now - timedelta(minutes=display_minutes)
    first = display_start.replace(
        minute=display_start.minute - display_start.minute % 5, second=0, microsecond=0
    )
    grouped: dict[str, list[dict]] = defaultdict(list)
    for s in signals:
        key = primary_topic(s)
        if key != UNTAGGED and not s.get("duplicate_of") and s["event_time"] <= now:
            grouped[key].append(s)

    cells = []
    for topic, items in sorted(grouped.items()):
        if not any(s["event_time"] >= display_start for s in items):
            continue
        baseline = mpi_baseline(topic)
        bucket = first
        while bucket <= now:
            at = min(bucket + slot, now)
            window_start = at - timedelta(minutes=window_minutes)
            window = [s for s in items if window_start <= s["event_time"] <= at]
            count = sum(
                max(bucket, display_start) <= s["event_time"] < bucket + slot for s in items
            )
            if window:
                mpi = _mpi(window, topic, baseline, window_minutes, at, weights, source_weights)
                enough = len(window) >= MIN_SIGNALS_FOR_CLUSTER
                cells.append(
                    {
                        "topic_cluster": topic,
                        "time_bucket": bucket,
                        "score": mpi.mpi_score if enough else None,
                        "signal_count": count,
                        "velocity_score": mpi.velocity_score,
                        "sentiment_score": mpi.sentiment_score,
                    }
                )
            bucket += slot
    return cells


def load_mpi_grid(conn, now: datetime, display_minutes: int = 60) -> list[dict]:
    """Build the heat map from the database with the window that detection uses."""
    window = int(os.environ.get("SIGNAL_WINDOW_MINUTES", "60"))
    start = now - timedelta(minutes=display_minutes + window + 5)
    return mpi_grid(
        _load_signals(conn, now, start),
        now,
        mpi_baseline=lambda topic: get_baseline(conn, topic, window),
        display_minutes=display_minutes,
        window_minutes=window,
    )


def evaluate_clusters(
    dsn: str | None = None,
    window_minutes: int | None = None,
    now: datetime | None = None,
    log_decisions: bool = True,
) -> list[dict]:
    """Evaluate all clusters from the database and log every decision."""
    dsn = dsn or os.environ.get("POSTGRES_DSN", _DSN_DEFAULT)
    window = window_minutes or int(os.environ.get("SIGNAL_WINDOW_MINUTES", "60"))
    now = now or datetime.now(tz=timezone.utc)
    config = load_config()
    try:
        conn = psycopg2.connect(dsn)
    except psycopg2.OperationalError as exc:
        logger.error("DB unavailable during detection: %s", exc)
        return []
    try:
        with conn:
            signals = _load_signals(conn, now, now - timedelta(hours=config.lookback_hours))
            if not signals:
                logger.info("No signals in the last %d hours", config.lookback_hours)
                return []
            results = evaluate_snapshot(
                signals,
                _load_history(conn, now, config),
                now,
                config,
                mpi_baseline=lambda topic: get_baseline(conn, topic, window),
                window_minutes=window,
                detector=active_detector(),
                threshold=mpi_threshold(),
            )
            if log_decisions:
                _log_decisions(conn, results, now, config)
    finally:
        conn.close()

    logger.info(
        "Detection (%s): clusters=%d alerts=%d mpi_alerts=%d cusum_alerts=%d",
        active_detector(),
        len(results),
        sum(r["alert"] for r in results),
        sum(r["mpi_alert"] for r in results),
        sum(r["surge"]["alert"] for r in results),
    )
    return results


# ── private ───────────────────────────────────────────────────────────────────


def _mpi(
    signals: list[dict],
    topic: str,
    baseline: float,
    window_minutes: int,
    now: datetime,
    weights: dict[str, float],
    source_weights: dict[str, float],
) -> MPIResult:
    """The MPI at time now, measured on event time. Used to decide and to draw."""
    return calculate_mpi(
        [{**s, "collected_at": s["event_time"]} for s in signals],
        topic_cluster=topic,
        baseline_avg_signals=baseline,
        window_minutes=window_minutes,
        now=now,
        weights=weights,
        source_weights=source_weights,
    )


def _load_signals(conn, now: datetime, start: datetime) -> list[dict]:
    sql = f"""
        SELECT * FROM (
            SELECT event_id::text, source, author, category, sentiment, sentiment_target,
                   urgency, intent_stage,
                   confidence::float, calibrated_confidence::float, topic_tags,
                   {CLUSTER_SQL} AS topic_cluster, duplicate_of::text,
                   {EVENT_TIME_SQL} AS event_time
            FROM enriched_signals
            WHERE collected_at > %(start)s AND collected_at <= %(now)s
              AND category IN ('opportunity', 'threat')
        ) s
        WHERE event_time > %(start)s
        ORDER BY event_time
    """
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(sql, {"start": start, "now": now})
        return [dict(r) for r in cur.fetchall()]


def _load_history(conn, now: datetime, config: DetectorConfig) -> History:
    start, end = baseline_period(now, config)
    history = History()
    with conn.cursor() as cur:
        # Noise and failures prove the system was running, so they mark hours as active.
        cur.execute(
            """
            SELECT DISTINCT date_trunc('hour', collected_at) FROM enriched_signals
            WHERE collected_at >= %s AND collected_at < %s
            """,
            (start, end),
        )
        for (hour,) in cur.fetchall():
            history.mark_active(hour_index(hour))
        cur.execute(
            f"""
            SELECT topic_cluster, hour, COUNT(*) FROM (
                SELECT {CLUSTER_SQL} AS topic_cluster,
                       date_trunc('hour', {EVENT_TIME_SQL}) AS hour
                FROM enriched_signals
                WHERE collected_at >= %s AND collected_at < %s
                  AND category IN ('opportunity', 'threat') AND duplicate_of IS NULL
            ) s
            WHERE topic_cluster IS NOT NULL AND hour >= %s
            GROUP BY 1, 2
            """,
            (start, end, start),
        )
        for topic, hour, count in cur.fetchall():
            history.add(topic, hour_index(hour), int(count))
    return history.window(start, end)


def _log_decisions(conn, results: list[dict], now: datetime, config: DetectorConfig) -> None:
    bucket = now.replace(minute=now.minute - now.minute % 5, second=0, microsecond=0)
    active = active_detector()
    rows = []
    for r in results:
        details = {"surge": r["surge"], "evidence": r["evidence"], "signals": r["signal_count"]}
        rows.append(
            (now, bucket, r["topic_cluster"], "mpi", "mpi-1", r["mpi_score"],
             r["mpi_threshold"], r["mpi_alert"], active == "mpi", details)
        )  # fmt: skip
        rows.append(
            (now, bucket, r["topic_cluster"], "cusum", VERSION, r["surge"]["evidence"],
             config.threshold, r["surge"]["alert"], active == "cusum",
             {**details, "config": config.model_dump()})
        )  # fmt: skip
    if not rows:
        return
    with conn.cursor() as cur:
        psycopg2.extras.execute_values(
            cur,
            """
            INSERT INTO detector_decisions
                (decided_at, bucket, topic_cluster, detector, detector_version, score,
                 threshold, alerted, active, details)
            VALUES %s
            ON CONFLICT (bucket, topic_cluster, detector) DO UPDATE SET
                decided_at = EXCLUDED.decided_at,
                score = GREATEST(detector_decisions.score, EXCLUDED.score),
                alerted = detector_decisions.alerted OR EXCLUDED.alerted,
                active = EXCLUDED.active,
                details = EXCLUDED.details
            """,
            [(*row[:-1], psycopg2.extras.Json(row[-1])) for row in rows],
        )
