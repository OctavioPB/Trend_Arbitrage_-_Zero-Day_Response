"""MPIStream — runs surge detection continuously and publishes mpi_update events.

Detection itself lives in predictive.detection, the same code the Airflow DAG uses,
so both modes reach the same decision on the same data.

Timing
──────
  New signals trigger an evaluation at most every detection_min_interval_seconds.
  With no new signals it still runs every detection_max_interval_seconds, because
  silence is evidence too: it lets an ended surge fade.

An mpi_update event is published when a cluster's score moved by at least
mpi_change_threshold, or when its alert state is on.

Usage
─────
  python -m streaming.mpi_stream
  Set ENRICHMENT_MODE=streaming to activate.
"""

from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path

import psycopg2
from kafka import KafkaConsumer, TopicPartition
from kafka.structs import OffsetAndMetadata

from ingestion.config.kafka_config import (
    BOOTSTRAP_SERVERS,
    TOPIC_ENRICHED,
    create_producer,
    publish_with_retry,
)
from predictive.arbitrage_gap import refresh_saturation
from predictive.detection import evaluate_clusters
from predictive.mpi_archiver import archive_results
from streaming._offsets import commit_offsets, load_offsets, poll_for_assignment

logger = logging.getLogger(__name__)

TOPIC_MPI_UPDATE: str = os.environ.get("KAFKA_TOPIC_MPI_UPDATE", "mpi_update")

_CONSUMER_GROUP = "mpi-stream"
_ARCHIVE_INTERVAL_S = 300.0  # mpi_history keeps one row per 5-minute bucket


def _load_config() -> dict:
    path = Path(os.environ.get("STREAMING_CONFIG_PATH", "config/streaming.json"))
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not load streaming.json: %s — using defaults", exc)
        return {}


class MPIStream:
    """Watches enriched_signals and publishes mpi_update events."""

    def __init__(self, config: dict | None = None) -> None:
        cfg = config or _load_config()
        self._min_interval_s = float(cfg.get("detection_min_interval_seconds", 30))
        self._max_interval_s = float(cfg.get("detection_max_interval_seconds", 300))
        self._change_threshold = float(cfg.get("mpi_change_threshold", 0.05))
        self._poll_timeout_ms = int(cfg.get("consumer_poll_timeout_ms", 1000))
        self._dsn: str = os.environ.get(
            "POSTGRES_DSN", "postgresql://trend:trend@localhost:5432/trend_arbitrage"
        )
        self._running = False
        self._dirty = True
        self._last_run = float("-inf")
        self._last_archive = float("-inf")
        self._last_mpi: dict[str, float] = {}

    # ── Public API ─────────────────────────────────────────────────────────────

    def run_forever(self) -> None:
        self._running = True
        producer = create_producer()
        consumer = self._create_consumer()
        logger.info(
            "MPIStream started (interval=%.0f-%.0fs change_threshold=%.2f)",
            self._min_interval_s,
            self._max_interval_s,
            self._change_threshold,
        )
        try:
            while self._running:
                records = consumer.poll(timeout_ms=self._poll_timeout_ms)
                offsets = {tp: msgs[-1].offset + 1 for tp, msgs in records.items() if msgs}
                self._dirty = self._dirty or bool(offsets)
                if self._due(time.monotonic()):
                    self._evaluate(producer)
                if offsets:
                    self._commit(consumer, offsets)
        finally:
            consumer.close()
            logger.info("MPIStream stopped")

    def stop(self) -> None:
        self._running = False

    # ── Detection ──────────────────────────────────────────────────────────────

    def _due(self, now: float) -> bool:
        elapsed = now - self._last_run
        return elapsed >= (self._min_interval_s if self._dirty else self._max_interval_s)

    def _evaluate(self, producer) -> None:
        self._last_run = time.monotonic()
        self._dirty = False
        try:
            results = evaluate_clusters(dsn=self._dsn)
        except Exception as exc:  # noqa: BLE001 — keep streaming; the next run tries again
            logger.error("Detection failed: %s", exc)
            self._dirty = True
            return

        if self._last_run - self._last_archive >= _ARCHIVE_INTERVAL_S:
            archive_results(results, dsn=self._dsn)
            self._last_archive = self._last_run

        for result in results:
            topic = result["topic_cluster"]
            moved = abs(result["mpi_score"] - self._last_mpi.get(topic, -1.0))
            if moved < self._change_threshold and not result["alert"]:
                continue
            try:
                event = {"event_type": "mpi_update", **result}
                publish_with_retry(producer, TOPIC_MPI_UPDATE, event, key=topic)
                self._last_mpi[topic] = result["mpi_score"]
            except Exception as exc:  # noqa: BLE001
                logger.error("Failed to publish mpi_update for cluster=%r: %s", topic, exc)

        try:  # after publishing, so a slow lookup cannot delay an alert
            refresh_saturation(results, dsn=self._dsn, limit=1)
        except Exception as exc:  # noqa: BLE001
            logger.error("Saturation lookup failed: %s", exc)

    # ── Kafka helpers ──────────────────────────────────────────────────────────

    def _commit(self, consumer: KafkaConsumer, offsets: dict[TopicPartition, int]) -> None:
        consumer.commit({tp: OffsetAndMetadata(o, "", -1) for tp, o in offsets.items()})
        try:
            with psycopg2.connect(self._dsn) as conn:
                commit_offsets(
                    conn,
                    _CONSUMER_GROUP,
                    TOPIC_ENRICHED,
                    {tp.partition: o for tp, o in offsets.items()},
                )
                conn.commit()
        except psycopg2.OperationalError as exc:
            logger.warning("Could not persist offsets to DB: %s", exc)

    def _create_consumer(self) -> KafkaConsumer:
        consumer = KafkaConsumer(
            bootstrap_servers=BOOTSTRAP_SERVERS.split(","),
            group_id=_CONSUMER_GROUP,
            enable_auto_commit=False,
            auto_offset_reset="earliest",
            value_deserializer=lambda b: b,
            consumer_timeout_ms=-1,
        )
        consumer.subscribe([TOPIC_ENRICHED])
        poll_for_assignment(consumer)
        self._seek_to_stored_offsets(consumer)
        return consumer

    def _seek_to_stored_offsets(self, consumer: KafkaConsumer) -> None:
        try:
            with psycopg2.connect(self._dsn) as conn:
                stored = load_offsets(conn, _CONSUMER_GROUP, TOPIC_ENRICHED)
            for tp in consumer.assignment():
                if tp.partition in stored:
                    consumer.seek(tp, stored[tp.partition])
        except psycopg2.OperationalError as exc:
            logger.warning("Could not load stored offsets: %s", exc)


# ── Entry point ───────────────────────────────────────────────────────────────


def main() -> None:
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(name)s %(levelname)s %(message)s",
    )

    mode = os.environ.get("ENRICHMENT_MODE", "batch").lower()
    if mode != "streaming":
        logger.info(
            "ENRICHMENT_MODE=%s — MPI stream not started (set ENRICHMENT_MODE=streaming)",
            mode,
        )
        return

    MPIStream().run_forever()


if __name__ == "__main__":
    main()
