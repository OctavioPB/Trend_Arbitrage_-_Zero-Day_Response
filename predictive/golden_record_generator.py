"""Golden record generator — produces and persists a golden record when MPI crosses threshold.

expires_at is computed from velocity decay, NOT a fixed offset from created_at.
High-velocity trends saturate faster → shorter TTL.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any

import psycopg2
import psycopg2.extras

from etl.tasks.entity_extractor import extract_audience_proxy
from ingestion.config.kafka_config import create_producer, publish_with_retry
from predictive.detection import CLUSTER_SQL, EVENT_TIME_SQL
from predictive.evidence import summarize
from predictive.verification import REJECTED, UNVERIFIED, verify

logger = logging.getLogger(__name__)

TOPIC_GOLDEN_READY = "golden_record_ready"

# Velocity-based TTL constants
_BASE_TTL_HOURS = 8.0   # TTL when velocity_score = 0.0 (slow-moving trend)
_MIN_TTL_HOURS = 1.0    # TTL when velocity_score = 1.0 (viral, saturates fast)


def generate_for_alert(result: dict) -> dict | None:
    """Create a Golden Record unless this cluster already has a recent one.

    Without this check a trend that lasts an hour would produce a dozen records and a
    dozen verification calls.
    """
    topic = result["topic_cluster"]
    minutes = int(os.environ.get("GOLDEN_RECORD_COOLDOWN_MINUTES", "60"))
    with psycopg2.connect(_dsn()) as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT 1 FROM golden_records
            WHERE topic_cluster = %s AND created_at > NOW() - (%s * INTERVAL '1 minute')
            LIMIT 1
            """,
            (topic, minutes),
        )
        if cur.fetchone():
            logger.info("Golden record for cluster=%r is still recent — skipping", topic)
            return None
    return generate_and_persist(result)


def generate_and_persist(mpi_result_dict: dict) -> dict:
    """Verify the triggered cluster, write a Golden Record, and publish it to Kafka.

    Args:
        mpi_result_dict: Result from predictive.detection for one cluster.

    Returns:
        Golden Record dict, ready for AlertNotifier.fire() and PlaybookEngine.run().
    """
    dsn = _dsn()
    now = datetime.now(tz=timezone.utc)

    topic_cluster: str = mpi_result_dict["topic_cluster"]
    mpi_score: float = mpi_result_dict["mpi_score"]
    velocity_score: float = mpi_result_dict["velocity_score"]
    signal_count: int = mpi_result_dict["signal_count"]
    window_minutes: int = int(os.environ.get("SIGNAL_WINDOW_MINUTES", "60"))

    signals = _fetch_cluster_signals(dsn, topic_cluster, window_minutes)
    originals = [s for s in signals if not s.get("duplicate_of")]
    evidence = dict(mpi_result_dict.get("evidence") or summarize(signals))
    evidence["detector"] = mpi_result_dict.get("detector", "mpi")
    evidence["surge"] = mpi_result_dict.get("surge")

    # Strongest evidence first: the verifier reads a limited number of posts.
    ranked = sorted(originals, key=lambda s: -float(s.get("confidence") or 0))
    status, verdict = verify(topic_cluster, ranked)
    display_name = topic_cluster.replace("-", " ")
    if verdict:
        display_name = verdict.display_name.strip() or display_name
        evidence["verification"] = {
            "verdict": verdict.verdict,
            "summary": verdict.summary,
            "supporting_event_ids": [
                ranked[n - 1]["event_id"] for n in verdict.supporting_signals
            ],
        }

    audience_proxy = extract_audience_proxy(originals)
    recommended_action = _make_recommended_action(display_name, mpi_score, evidence, status)
    expires_at = _compute_expires_at(velocity_score, now)

    record_id = _write_golden_record(
        dsn=dsn,
        topic_cluster=topic_cluster,
        mpi_score=mpi_score,
        signal_count=signal_count,
        audience_proxy=audience_proxy,
        recommended_action=recommended_action,
        expires_at=expires_at,
        evidence=evidence,
        verification_status=status,
        display_name=display_name,
    )

    record = {
        "id": record_id,
        "topic_cluster": topic_cluster,
        "display_name": display_name,
        "mpi_score": mpi_score,
        "signal_count": signal_count,
        "urgency": evidence.get("urgency"),
        "recommended_action": recommended_action,
        "expires_at": expires_at.isoformat(),
        "audience_proxy": audience_proxy,
        "evidence": evidence,
        "verification_status": status,
    }
    _publish_golden_record_ready(record)

    logger.info(
        "Golden record created: id=%s cluster=%r mpi=%.3f verification=%s expires_at=%s",
        record_id,
        topic_cluster,
        mpi_score,
        status,
        expires_at.isoformat(),
    )
    return record


def _dsn() -> str:
    return os.environ.get(
        "POSTGRES_DSN", "postgresql://trend:trend@localhost:5432/trend_arbitrage"
    )


def _compute_expires_at(velocity_score: float, now: datetime) -> datetime:
    """Compute TTL based on velocity.

    High velocity → trend saturates quickly → shorter TTL.
    Range: [_MIN_TTL_HOURS, _BASE_TTL_HOURS] depending on velocity.
    """
    ttl_hours = _BASE_TTL_HOURS - (velocity_score * (_BASE_TTL_HOURS - _MIN_TTL_HOURS))
    ttl_hours = max(ttl_hours, _MIN_TTL_HOURS)
    return now + timedelta(hours=ttl_hours)


def is_threat_led(evidence: dict) -> bool:
    """True when either the classifier balance or the verifier says this is a threat."""
    verdict = (evidence.get("verification") or {}).get("verdict")
    return verdict == "threat" or float(evidence.get("direction") or 0.0) < 0


def _make_recommended_action(
    topic: str, mpi_score: float, evidence: dict, verification_status: str
) -> str:
    if verification_status == REJECTED:
        verdict = evidence.get("verification", {}).get("verdict", "")
        return f"Do not act on '{topic}' — verification judged it {verdict.replace('_', ' ')}."
    if is_threat_led(evidence):
        return (
            f"Prepare a defensive response on '{topic}' — the signals are mostly threats. "
            "Do not increase bids."
        )
    prefix = "Review first (not verified). " if verification_status == UNVERIFIED else ""
    if evidence.get("needs_review"):
        reasons = "; ".join(evidence.get("review_reasons") or [])
        return f"Review '{topic}' before acting — {reasons}."
    if mpi_score >= 0.9:
        return (
            f"{prefix}Activate paid acquisition for '{topic}' — pressure is very high and "
            "the window may close within hours."
        )
    if mpi_score >= 0.72:
        return (
            f"{prefix}Prepare an audience segment for '{topic}' — momentum is building. "
            "Launch within 24 hours."
        )
    return f"{prefix}Monitor '{topic}' — a surge was detected but overall pressure is moderate."


def _fetch_cluster_signals(dsn: str, topic_cluster: str, window_minutes: int) -> list[dict]:
    """Fetch enriched signals for the given topic cluster from the rolling window."""
    sql = f"""
        SELECT event_id::text, source, url, author, topic_tags, raw_text, reasoning,
               category, sentiment, urgency, intent_stage, engagement_score,
               confidence::float, calibrated_confidence::float, duplicate_of::text
        FROM enriched_signals
        WHERE {EVENT_TIME_SQL} >= NOW() - (%s * INTERVAL '1 minute')
          AND category IN ('opportunity', 'threat')
          AND {CLUSTER_SQL} = %s
        ORDER BY collected_at DESC
        LIMIT 500
    """
    try:
        with psycopg2.connect(dsn) as conn:
            with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(sql, (window_minutes, topic_cluster))
                rows = cur.fetchall()
        return [
            {
                **dict(r),
                "topic_tags": r["topic_tags"] or [],
                "metadata": {},
            }
            for r in rows
        ]
    except psycopg2.OperationalError as exc:
        logger.warning("DB error fetching cluster signals: %s — using empty audience proxy", exc)
        return []


def _write_golden_record(
    dsn: str,
    topic_cluster: str,
    mpi_score: float,
    signal_count: int,
    audience_proxy: dict[str, Any],
    recommended_action: str,
    expires_at: datetime,
    evidence: dict[str, Any],
    verification_status: str,
    display_name: str,
) -> str:
    sql = """
        INSERT INTO golden_records
            (topic_cluster, mpi_score, signal_count, audience_proxy,
             recommended_action, expires_at, evidence, verification_status, display_name)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id::text
    """
    with psycopg2.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql,
                (
                    topic_cluster,
                    mpi_score,
                    signal_count,
                    json.dumps(audience_proxy),
                    recommended_action,
                    expires_at,
                    json.dumps(evidence),
                    verification_status,
                    display_name,
                ),
            )
            record_id: str = cur.fetchone()[0]
        conn.commit()
    return record_id


def _publish_golden_record_ready(record: dict) -> None:
    """Announce the record. Consumers must check verification_status and direction."""
    event = {
        "event_type": "golden_record_ready",
        "golden_record_id": record["id"],
        "topic_cluster": record["topic_cluster"],
        "display_name": record["display_name"],
        "mpi_score": record["mpi_score"],
        "verification_status": record["verification_status"],
        "direction": record["evidence"].get("direction"),
        "needs_review": record["evidence"].get("needs_review"),
        "created_at": datetime.now(tz=timezone.utc).isoformat(),
        "expires_at": record["expires_at"],
    }
    try:
        producer = create_producer()
        publish_with_retry(producer, TOPIC_GOLDEN_READY, event, key=record["id"])
    except Exception as exc:  # noqa: BLE001 — Kafka down must not roll back the DB write
        logger.error(
            "Failed to publish golden_record_ready for id=%s: %s — DB record is persisted",
            record["id"],
            exc,
        )
