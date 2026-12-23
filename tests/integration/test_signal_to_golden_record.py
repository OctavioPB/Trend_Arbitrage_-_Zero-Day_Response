"""A known signal travels to the correct Golden Record, in batch and streaming paths.

Needs PostgreSQL migrated to head (POSTGRES_DSN). The LLM and Kafka are replaced, so
the test checks this project's code and schema, not the models or the broker.
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import psycopg2
import pytest

from etl.llm.base import LLMUnavailableError
from etl.tasks.db_writer import write_enriched_signals
from etl.tasks.llm_classifier import classify_batch_sync
from etl.tasks.retry_failed import load_failed_events
from predictive.detection import evaluate_clusters
from predictive.golden_record_generator import generate_for_alert
from streaming.mpi_stream import MPIStream
from tests.fakes import FakeProvider, classification, verification

DSN = os.environ.get("POSTGRES_DSN", "postgresql://trend:trend@localhost:5432/trend_arbitrage")


@pytest.fixture
def topic(db_conn):
    """A unique topic. Only rows created for it are removed afterwards."""
    name = f"it-{uuid.uuid4().hex[:10]}"
    yield name
    db_conn.rollback()
    with db_conn.cursor() as cur:
        cur.execute("DELETE FROM enriched_signals WHERE url LIKE %s", (f"https://{name}/%",))
        for table in ("golden_records", "detector_decisions", "mpi_history"):
            cur.execute(f"DELETE FROM {table} WHERE topic_cluster = %s", (name,))
    db_conn.commit()


@pytest.fixture(autouse=True)
def _no_kafka(monkeypatch):
    monkeypatch.setenv("SATURATION_ENABLED", "false")  # no network in tests
    with (
        patch("predictive.golden_record_generator.create_producer"),
        patch("predictive.golden_record_generator.publish_with_retry") as publish,
    ):
        yield publish


_WORDS = "price stock queue refund range battery colour delivery warranty weight".split()


def _events(topic: str, n: int = 10) -> list[dict]:
    now = datetime.now(tz=timezone.utc)
    return [
        {
            "event_id": str(uuid.uuid4()),
            "source": ["reddit", "news", "twitter"][i % 3],
            "collected_at": now.isoformat(),
            "published_at": (now - timedelta(minutes=i)).isoformat(),
            "raw_text": f"{topic} {_WORDS[i % 10]} question number {i}",
            "url": f"https://{topic}/{i}",
            "author": f"author{i}",
            "engagement_score": 1.0,
            "metadata": {},
        }
        for i in range(n)
    ]


def _llm(category: str, topic: str, verdict: str | None = None) -> FakeProvider:
    # Mixed case and spaces on purpose: grouping must not depend on them.
    label = topic.replace("-", " ").title()

    def answer(schema: str, _user: str) -> object:
        if schema == "VerificationResult":
            return verification(verdict=verdict or category)
        return classification(category=category, topic_tags=[label, "Extra Tag"])

    return FakeProvider(answer)


def _ingest(events: list[dict], provider: FakeProvider) -> list[dict]:
    with patch("etl.tasks.llm_classifier.get_provider", return_value=provider):
        enriched = classify_batch_sync(events)
    write_enriched_signals(enriched)
    return enriched


def _detect(topic: str) -> dict:
    return next(r for r in evaluate_clusters(DSN) if r["topic_cluster"] == topic)


def _generate(result: dict, provider: FakeProvider) -> dict | None:
    with patch("predictive.verification.get_provider", return_value=provider):
        return generate_for_alert(result)


@pytest.mark.parametrize("detector", ["mpi", "cusum"])
def test_batch_path(topic, db_conn, monkeypatch, _no_kafka, detector) -> None:
    monkeypatch.setenv("DETECTOR", detector)
    provider = _llm("opportunity", topic)
    _ingest(_events(topic), provider)

    result = _detect(topic)
    assert result["alert"] is True
    assert result["evidence"]["independent_authors"] == 10
    assert result["evidence"]["sources"] == ["news", "reddit", "twitter"]

    record = _generate(result, provider)
    assert record["verification_status"] == "verified"
    assert record["audience_proxy"]["twitter_handles"]  # needs the author column
    assert len(record["evidence"]["verification"]["supporting_event_ids"]) == 2
    assert _no_kafka.call_args.args[2]["verification_status"] == "verified"
    assert _generate(result, provider) is None  # cooldown prevents a second record

    with db_conn.cursor() as cur:
        cur.execute(
            "SELECT detector, active FROM detector_decisions WHERE topic_cluster = %s", (topic,)
        )
        assert dict(cur.fetchall()) == {"mpi": detector == "mpi", "cusum": detector == "cusum"}


def test_streaming_path_reaches_the_same_decision(topic, monkeypatch) -> None:
    monkeypatch.setenv("POSTGRES_DSN", DSN)
    _ingest(_events(topic), _llm("opportunity", topic))
    batch = _detect(topic)

    with patch("streaming.mpi_stream.publish_with_retry") as publish:
        MPIStream(config={})._evaluate(MagicMock())
    event = next(c.args[2] for c in publish.call_args_list if c.kwargs["key"] == topic)
    json.dumps(event)
    assert event["alert"] == batch["alert"]
    assert event["evidence"] == batch["evidence"]
    assert event["mpi_score"] == pytest.approx(batch["mpi_score"], abs=0.05)


def test_threats_get_a_defensive_action(topic) -> None:
    provider = _llm("threat", topic)
    _ingest(_events(topic), provider)
    record = _generate(_detect(topic), provider)
    assert "defensive" in record["recommended_action"]
    assert record["evidence"]["direction"] == -1.0


def test_sentiment_target_reaches_the_evidence(topic, db_conn) -> None:
    with patch("predictive.detection.summarize", side_effect=lambda window: window[0]) as spy:
        _ingest(_events(topic), _llm("opportunity", topic))
        evaluate_clusters(DSN, log_decisions=False)
    window = next(c.args[0] for c in spy.call_args_list if c.args[0][0]["topic_cluster"] == topic)
    assert {s["sentiment_target"] for s in window} == {"category"}


def test_verifier_outage_still_creates_an_unverified_record(topic) -> None:
    _ingest(_events(topic), _llm("opportunity", topic))

    def down(*_: str) -> object:
        raise LLMUnavailableError("down")

    record = _generate(_detect(topic), FakeProvider(down))
    assert record["verification_status"] == "unverified"


def test_llm_outage_is_recovered_without_loss(topic, db_conn) -> None:
    def down(*_: str) -> object:
        raise LLMUnavailableError("down")

    events = _events(topic, 5)
    _ingest(events, FakeProvider(down))
    ids = [e["event_id"] for e in events]

    def rows() -> list[tuple]:
        db_conn.rollback()
        with db_conn.cursor() as cur:
            cur.execute(
                "SELECT classification_status, category, classification_attempts "
                "FROM enriched_signals WHERE event_id = ANY(%s::uuid[])",
                (ids,),
            )
            return cur.fetchall()

    assert rows() == [("failed", None, 1)] * 5  # never noise

    assert not {e["event_id"] for e in load_failed_events(dsn=DSN)} & set(ids)  # backs off
    with db_conn.cursor() as cur:
        cur.execute(
            "UPDATE enriched_signals SET enriched_at = NOW() - INTERVAL '10 minutes' "
            "WHERE event_id = ANY(%s::uuid[])",
            (ids,),
        )
    db_conn.commit()
    retry = [e for e in load_failed_events(dsn=DSN) if e["event_id"] in ids]
    assert len(retry) == 5
    _ingest(retry, _llm("opportunity", topic))
    assert rows() == [("ok", "opportunity", 2)] * 5


def test_a_good_classification_is_never_overwritten(topic, db_conn) -> None:
    events = _events(topic, 1)
    _ingest(events, _llm("opportunity", topic))
    _ingest(events, _llm("threat", topic))
    with db_conn.cursor() as cur:
        cur.execute(
            "SELECT category FROM enriched_signals WHERE event_id = %s", (events[0]["event_id"],)
        )
        assert cur.fetchone() == ("opportunity",)


def test_copies_across_batches_count_once(topic) -> None:
    text = f"{topic} recalls forty thousand scooters after reports that batteries overheat at night"
    for _ in range(3):
        batch = [{**e, "raw_text": text} for e in _events(topic, 6)]
        _ingest(batch, _llm("opportunity", topic))
    assert topic not in {r["topic_cluster"] for r in evaluate_clusters(DSN)}


def test_schema_is_at_head(db_conn) -> None:
    db_conn.rollback()
    with db_conn.cursor() as cur:
        try:
            cur.execute("SELECT version_num FROM alembic_version")
        except psycopg2.Error:
            pytest.fail("Run 'alembic upgrade head' first")
        assert cur.fetchone()[0] >= "014"
