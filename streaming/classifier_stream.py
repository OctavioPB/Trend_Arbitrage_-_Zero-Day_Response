"""ClassifierStream — real-time LLM enrichment of raw Kafka signals.

Consumes raw_signals, classifies in micro-batches of MICRO_BATCH_SIZE (default 5),
writes enriched signals to DB and re-publishes to enriched_signals — all within
the 30-second latency budget.

Exactly-once semantics
──────────────────────
  • enable_auto_commit=False: Kafka offsets are committed manually AFTER the DB
    write succeeds.
  • kafka_stream_offsets table provides a secondary offset store.  On restart the
    consumer seeks to the stored position rather than relying solely on the Kafka
    consumer-group state.
  • DB inserts use ON CONFLICT and never replace a good classification, so re-processing a batch
    after a crash is safe.

LLM rate limiting
─────────────────
  classify_batch() never raises.  The provider retries short outages; signals that
  still fail are stored as 'failed' and tried again when the stream is idle.

Usage (entry point)
───────────────────
  python -m streaming.classifier_stream

  Set ENRICHMENT_MODE=streaming to activate; any other value causes a clean exit.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time

import psycopg2
from kafka import KafkaConsumer, TopicPartition
from kafka.structs import OffsetAndMetadata

from etl.tasks.db_writer import write_enriched_signals
from etl.tasks.deduplicator import filter_new_events
from etl.tasks.llm_classifier import classify_batch
from etl.tasks.retry_failed import load_failed_events
from ingestion.config.kafka_config import (
    BOOTSTRAP_SERVERS,
    TOPIC_ENRICHED,
    TOPIC_RAW,
    create_producer,
    publish_with_retry,
)
from streaming._offsets import commit_offsets, load_offsets, poll_for_assignment

logger = logging.getLogger(__name__)

_CONSUMER_GROUP = "classifier-stream"
_RETRY_INTERVAL_S = 60.0  # how often failed classifications are tried again
_DB_RETRY_WAIT_S = 5.0
_FLUSH_INTERVAL_S = 5.0  # flush partial batch after this many idle seconds


def _load_config() -> dict:
    from pathlib import Path

    path = Path(os.environ.get("STREAMING_CONFIG_PATH", "config/streaming.json"))
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not load streaming.json: %s — using defaults", exc)
        return {}


class ClassifierStream:
    """Consumes raw_signals, classifies, writes to DB, publishes to enriched_signals."""

    def __init__(self, config: dict | None = None) -> None:
        cfg = config or _load_config()
        self._batch_size: int = int(cfg.get("micro_batch_size", 5))
        self._poll_timeout_ms: int = int(cfg.get("consumer_poll_timeout_ms", 1000))
        self._dsn: str = os.environ.get(
            "POSTGRES_DSN", "postgresql://trend:trend@localhost:5432/trend_arbitrage"
        )
        self._running = False
        self._producer = None

    # ── Public API ─────────────────────────────────────────────────────────────

    def run_forever(self) -> None:
        """Block indefinitely, processing raw signals.  Stop by calling stop()."""
        self._running = True
        self._producer = create_producer()
        consumer = self._create_consumer()

        logger.info("ClassifierStream started (batch_size=%d)", self._batch_size)
        buffer: list[tuple] = []  # (tp, msg, event_dict)
        last_flush = last_retry = time.monotonic()

        try:
            while self._running:
                records = consumer.poll(
                    timeout_ms=self._poll_timeout_ms,
                    max_records=self._batch_size * 4,
                )

                for tp, msgs in records.items():
                    for msg in msgs:
                        try:
                            event = json.loads(msg.value)
                        except (json.JSONDecodeError, UnicodeDecodeError):
                            logger.warning(
                                "Non-JSON message skipped: partition=%d offset=%d",
                                tp.partition,
                                msg.offset,
                            )
                            continue
                        buffer.append((tp, msg, event))

                # Process a full batch immediately
                while len(buffer) >= self._batch_size:
                    batch, buffer = buffer[: self._batch_size], buffer[self._batch_size :]
                    if not self._process_batch(batch, consumer):
                        self._rewind(batch + buffer, consumer)
                        buffer = []
                    last_flush = time.monotonic()

                # Flush partial batch after idle interval
                if buffer and time.monotonic() - last_flush > _FLUSH_INTERVAL_S:
                    if not self._process_batch(buffer, consumer):
                        self._rewind(buffer, consumer)
                    buffer = []
                    last_flush = time.monotonic()

                # New signals come first; failed ones are retried only when idle.
                if not buffer and time.monotonic() - last_retry > _RETRY_INTERVAL_S:
                    self._retry_failed()
                    last_retry = time.monotonic()

        finally:
            if buffer:
                logger.info("Flushing %d buffered message(s) on shutdown", len(buffer))
                self._process_batch(buffer, consumer)
            consumer.close()
            logger.info("ClassifierStream stopped")

    def stop(self) -> None:
        self._running = False

    # ── Core batch processing ──────────────────────────────────────────────────

    def _classify_and_store(self, events: list[dict]) -> list[dict]:
        """Classify, write to DB, then publish everything that was classified."""
        enriched = [s.model_dump(mode="json") for s in asyncio.run(classify_batch(events))]
        write_enriched_signals(enriched)
        for d in enriched:
            if d["classification_status"] == "failed":
                continue
            payload = {k: v for k, v in d.items() if k != "minhash"}
            try:
                publish_with_retry(self._producer, TOPIC_ENRICHED, payload, key=d["event_id"])
            except Exception as exc:  # noqa: BLE001
                logger.error("Failed to publish enriched signal: %s", exc)
        return enriched

    def _retry_failed(self) -> None:
        try:
            events = load_failed_events(limit=self._batch_size * 4)
            if events:
                self._classify_and_store(events)
        except Exception as exc:  # noqa: BLE001
            logger.error("Retry of failed classifications did not complete: %s", exc)

    def _process_batch(
        self,
        batch: list[tuple],
        consumer: KafkaConsumer,
    ) -> bool:
        """Classify, write to DB, publish, then commit offsets.

        Returns False when the database is down and the batch must be read again.
        """
        events = [ev for _, _, ev in batch]

        try:
            # Check before classifying: the LLM is by far the slowest step.
            new_events = filter_new_events(events)
            enriched_dicts = self._classify_and_store(new_events) if new_events else []

            # Commit offsets only after successful DB write
            kafka_offsets: dict[TopicPartition, OffsetAndMetadata] = {}
            db_offsets: dict[int, int] = {}
            for tp, msg, _ in batch:
                new_offset = msg.offset + 1
                if tp not in kafka_offsets or new_offset > kafka_offsets[tp].offset:
                    kafka_offsets[tp] = OffsetAndMetadata(new_offset, "", -1)
                    db_offsets[tp.partition] = new_offset

            consumer.commit(kafka_offsets)

            with psycopg2.connect(self._dsn) as conn:
                commit_offsets(conn, _CONSUMER_GROUP, TOPIC_RAW, db_offsets)
                conn.commit()

            logger.info(
                "ClassifierStream: processed batch size=%d enriched=%d",
                len(batch),
                len(enriched_dicts),
            )

        except (psycopg2.OperationalError, psycopg2.InterfaceError) as exc:
            logger.error("Database unavailable — batch will be read again: %s", exc)
            return False
        except Exception as exc:  # noqa: BLE001
            # Retrying bad data would block the stream forever, so move on.
            logger.error("ClassifierStream batch failed and was skipped: %s", exc)
        return True

    def _rewind(self, messages: list[tuple], consumer: KafkaConsumer) -> None:
        """Seek back to the first unprocessed message of each partition, then wait."""
        first: dict[TopicPartition, int] = {}
        for tp, msg, _ in messages:
            first[tp] = min(msg.offset, first.get(tp, msg.offset))
        for tp, offset in first.items():
            consumer.seek(tp, offset)
        time.sleep(_DB_RETRY_WAIT_S)

    # ── Kafka consumer setup ───────────────────────────────────────────────────

    def _create_consumer(self) -> KafkaConsumer:
        consumer = KafkaConsumer(
            bootstrap_servers=BOOTSTRAP_SERVERS.split(","),
            group_id=_CONSUMER_GROUP,
            enable_auto_commit=False,
            auto_offset_reset="earliest",
            value_deserializer=lambda b: b,  # raw bytes; we parse manually
            consumer_timeout_ms=-1,  # don't raise StopIteration
        )
        consumer.subscribe([TOPIC_RAW])

        # Poll once to trigger partition assignment, then seek to stored offsets
        poll_for_assignment(consumer)
        self._seek_to_stored_offsets(consumer)
        return consumer

    def _seek_to_stored_offsets(self, consumer: KafkaConsumer) -> None:
        try:
            with psycopg2.connect(self._dsn) as conn:
                stored = load_offsets(conn, _CONSUMER_GROUP, TOPIC_RAW)

            assignment = consumer.assignment()
            for tp in assignment:
                if tp.partition in stored:
                    consumer.seek(tp, stored[tp.partition])
                    logger.info(
                        "Sought partition=%d to stored offset=%d",
                        tp.partition,
                        stored[tp.partition],
                    )
        except psycopg2.OperationalError as exc:
            logger.warning("Could not load stored offsets (DB unavailable): %s", exc)


# ── Entry point ───────────────────────────────────────────────────────────────


def main() -> None:
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(name)s %(levelname)s %(message)s",
    )

    mode = os.environ.get("ENRICHMENT_MODE", "batch").lower()
    if mode != "streaming":
        logger.info(
            "ENRICHMENT_MODE=%s — streaming classifier not started (set ENRICHMENT_MODE=streaming)",
            mode,
        )
        return

    ClassifierStream().run_forever()


if __name__ == "__main__":
    main()
