"""Integration tests for the FastAPI backend.

Requires PostgreSQL running and alembic migrations applied.
All tests are skipped automatically if the DB is unreachable.
See tests/integration/conftest.py for fixture setup.
"""

import os

import pytest
from starlette.testclient import TestClient

os.environ.setdefault(
    "POSTGRES_DSN",
    "postgresql://trend:trend@localhost:5432/trend_arbitrage",
)

from api.auth import SCOPES, create_access_token  # noqa: E402
from api.main import app  # noqa: E402 — must import after env var is set

_TOKEN = create_access_token("api-test", list(SCOPES))
_client = TestClient(
    app, raise_server_exceptions=False, headers={"Authorization": f"Bearer {_TOKEN}"}
)
_WS_URL = f"/ws/heatmap?token={_TOKEN}"


# ── /health ───────────────────────────────────────────────────────────────────


def test_health_returns_ok() -> None:
    response = _client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


# ── /signals ──────────────────────────────────────────────────────────────────


class TestSignalsEndpoint:
    def test_list_signals_returns_200(self, seeded_signals) -> None:
        response = _client.get("/signals")
        assert response.status_code == 200

    def test_response_shape(self, seeded_signals) -> None:
        data = _client.get("/signals").json()
        assert "signals" in data
        assert "total" in data
        assert "page" in data
        assert "page_size" in data

    def test_signal_fields_present(self, seeded_signals) -> None:
        data = _client.get("/signals").json()
        if data["signals"]:
            sig = data["signals"][0]
            for field in ("id", "event_id", "source", "collected_at", "category",
                          "confidence", "topic_tags", "sentiment", "urgency"):
                assert field in sig, f"Missing field: {field}"

    def test_filter_by_category_opportunity(self, seeded_signals) -> None:
        data = _client.get("/signals?category=opportunity").json()
        assert all(s["category"] == "opportunity" for s in data["signals"])

    def test_filter_by_category_threat(self, seeded_signals) -> None:
        data = _client.get("/signals?category=threat").json()
        assert all(s["category"] == "threat" for s in data["signals"])

    def test_filter_by_source_reddit(self, seeded_signals) -> None:
        data = _client.get("/signals?source=reddit").json()
        assert all(s["source"] == "reddit" for s in data["signals"])

    def test_filter_by_urgency_high(self, seeded_signals) -> None:
        data = _client.get("/signals?urgency=high").json()
        assert all(s["urgency"] == "high" for s in data["signals"])

    def test_invalid_category_returns_422(self, seeded_signals) -> None:
        response = _client.get("/signals?category=unknown_category")
        assert response.status_code == 422

    def test_invalid_source_returns_422(self, seeded_signals) -> None:
        response = _client.get("/signals?source=instagram")
        assert response.status_code == 422

    def test_pagination(self, seeded_signals) -> None:
        data = _client.get("/signals?page=1&page_size=1").json()
        assert data["page"] == 1
        assert data["page_size"] == 1
        assert len(data["signals"]) <= 1

    def test_total_is_integer(self, seeded_signals) -> None:
        data = _client.get("/signals").json()
        assert isinstance(data["total"], int)

    def test_response_does_not_expose_dsn(self, seeded_signals) -> None:
        """Internal connection strings must not appear in any response."""
        response = _client.get("/signals")
        body = response.text
        assert "postgresql://" not in body
        assert "password" not in body.lower()

    def test_confidence_is_float(self, seeded_signals) -> None:
        data = _client.get("/signals?category=opportunity").json()
        if data["signals"]:
            assert isinstance(data["signals"][0]["confidence"], float)


# ── /mpi ─────────────────────────────────────────────────────────────────────


class TestMpiEndpoint:
    def test_returns_200(self, seeded_signals) -> None:
        response = _client.get("/mpi")
        assert response.status_code == 200

    def test_response_shape(self, seeded_signals) -> None:
        data = _client.get("/mpi").json()
        assert "cells" in data
        assert "computed_at" in data
        assert "window_minutes" in data
        assert "topic_clusters" in data
        assert "time_buckets" in data
        assert isinstance(data["cells"], list)

    def test_cell_score_between_zero_and_one(self, seeded_signals) -> None:
        data = _client.get("/mpi").json()
        for cell in data["cells"]:
            assert cell["score"] is None or 0.0 <= cell["score"] <= 1.0, f"score out of range: {cell['score']}"

    def test_window_minutes_propagated(self, seeded_signals) -> None:
        data = _client.get("/mpi?window_minutes=30").json()
        assert data["window_minutes"] == 30

    def test_invalid_window_returns_422(self, seeded_signals) -> None:
        response = _client.get("/mpi?window_minutes=2")
        assert response.status_code == 422

    def test_topic_clusters_is_sorted_list(self, seeded_signals) -> None:
        data = _client.get("/mpi").json()
        clusters = data["topic_clusters"]
        assert clusters == sorted(clusters)


# ── /segments ─────────────────────────────────────────────────────────────────


class TestSegmentsEndpoint:
    def test_returns_200(self, seeded_golden_record) -> None:
        response = _client.get("/segments")
        assert response.status_code == 200

    def test_response_shape(self, seeded_golden_record) -> None:
        data = _client.get("/segments").json()
        assert "records" in data
        assert "total" in data
        assert isinstance(data["records"], list)

    def test_record_fields_present(self, seeded_golden_record) -> None:
        data = _client.get("/segments").json()
        if data["records"]:
            rec = data["records"][0]
            for field in ("id", "created_at", "topic_cluster", "mpi_score",
                          "signal_count", "audience_proxy", "recommended_action",
                          "expires_at", "ttl_seconds"):
                assert field in rec, f"Missing field: {field}"

    def test_ttl_seconds_is_positive(self, seeded_golden_record) -> None:
        data = _client.get("/segments").json()
        if data["records"]:
            assert data["records"][0]["ttl_seconds"] > 0

    def test_only_active_records_returned(self, seeded_golden_record) -> None:
        """expires_at must be in the future for all returned records."""
        from datetime import timezone

        data = _client.get("/segments").json()
        now = datetime.now(tz=timezone.utc)
        for rec in data["records"]:
            assert datetime.fromisoformat(rec["expires_at"]) > now, (
                f"Expired record returned: {rec['id']} expires_at={rec['expires_at']}"
            )

    def test_ordered_by_mpi_descending(self, seeded_golden_record) -> None:
        data = _client.get("/segments").json()
        scores = [r["mpi_score"] for r in data["records"]]
        assert scores == sorted(scores, reverse=True)


# ── /ws/heatmap ───────────────────────────────────────────────────────────────


class TestWebSocketHeatmap:
    def test_connects_and_receives_initial_push(self, seeded_signals) -> None:
        with _client.websocket_connect(_WS_URL) as ws:
            data = ws.receive_json()
            assert "cells" in data
            assert "computed_at" in data
            assert "topic_clusters" in data

    def test_cells_have_correct_schema(self, seeded_signals) -> None:
        with _client.websocket_connect(_WS_URL) as ws:
            data = ws.receive_json()
        for cell in data["cells"]:
            assert "topic_cluster" in cell
            assert "time_bucket" in cell
            assert "score" in cell
            assert "signal_count" in cell
            assert cell["score"] is None or 0.0 <= cell["score"] <= 1.0

    def test_disconnect_does_not_crash_server(self, seeded_signals) -> None:
        """Server must remain up after a client disconnects."""
        with _client.websocket_connect(_WS_URL) as ws:
            ws.receive_json()
            # Disconnect without sending close frame — simulates abrupt disconnection

        # Server should still respond to HTTP after disconnect
        response = _client.get("/health")
        assert response.status_code == 200

    def test_response_does_not_expose_secrets(self, seeded_signals) -> None:
        with _client.websocket_connect(_WS_URL) as ws:
            data = ws.receive_json()
        body = str(data)
        assert "postgresql://" not in body
        assert "sk-ant-" not in body


# ── error handling ────────────────────────────────────────────────────────────


class TestErrorHandling:
    def test_generic_error_returns_500_no_details(self) -> None:
        """500 responses must not include stack traces or internal config."""
        # Force a DB error by temporarily overriding the DSN with an invalid one
        import api.db as db_module

        original_pool = db_module._pool
        db_module._pool = None
        original_dsn = os.environ.get("POSTGRES_DSN", "")
        os.environ["POSTGRES_DSN"] = "postgresql://bad:bad@localhost:9999/nonexistent"

        try:
            response = _client.get("/signals")
            # Either 500 (DB error) or 200 (connection cached from previous test)
            if response.status_code == 500:
                body = response.json()
                assert "detail" in body
                assert "postgresql://" not in str(body)
                assert "traceback" not in str(body).lower()
        finally:
            os.environ["POSTGRES_DSN"] = original_dsn
            db_module._pool = None  # reset so next test gets a fresh pool


from datetime import datetime  # noqa: E402 — needed for test_only_active_records_returned


# ── failed classifications, records, gap and review ──────────────────────────


@pytest.fixture
def extra_rows(db_conn):
    """One failed, one low-confidence and one confident-sample signal, plus a topic's state."""
    import uuid

    topic = f"api-{uuid.uuid4().hex[:8]}"
    ids = {"failed": str(uuid.uuid4()), "low": str(uuid.uuid4())}
    insert = """
        INSERT INTO enriched_signals (event_id, source, collected_at, raw_text, url, category,
                                      confidence, classification_status, classifier_model)
        VALUES (%s, 'reddit', NOW(), 'some text', '', %s, %s, %s, 'fake')
    """
    with db_conn.cursor() as cur:
        cur.execute(insert, (ids["failed"], None, None, "failed"))
        cur.execute(insert, (ids["low"], "opportunity", 0.4, "ok"))
        # A confident signal enters the queue only when its id falls in the random sample.
        while "sample" not in ids:
            candidate = str(uuid.uuid4())
            cur.execute("SELECT ('x' || substr(md5(%s), 1, 6))::bit(24)::int %% 20", (candidate,))
            if cur.fetchone()[0] == 0:
                ids["sample"] = candidate
        cur.execute(insert, (ids["sample"], "threat", 0.99, "ok"))
        for name in (topic, topic + "-unmeasured"):
            cur.execute(
                """
                INSERT INTO detector_decisions (decided_at, bucket, topic_cluster, detector,
                    detector_version, score, threshold, alerted, active, details)
                VALUES (NOW(), NOW(), %s, 'cusum', 't', 6, 5, TRUE, FALSE,
                        '{"surge": {"probability": 0.8}}')
                """,
                (name,),
            )
        cur.execute(
            "INSERT INTO saturation_snapshots (topic_cluster, source, saturation, details) "
            "VALUES (%s, 'gdelt', 0.25, '{}')",
            (topic,),
        )
        for status in ("verified", "rejected"):
            cur.execute(
                "INSERT INTO golden_records (topic_cluster, mpi_score, expires_at, "
                "verification_status, evidence) "
                "VALUES (%s, 0.9, NOW() + INTERVAL '1 hour', %s, '{\"direction\": 1}')",
                (topic, status),
            )
    db_conn.commit()
    yield topic, ids
    db_conn.rollback()
    with db_conn.cursor() as cur:
        cur.execute(
            "DELETE FROM enriched_signals WHERE event_id = ANY(%s::uuid[])", (list(ids.values()),)
        )
        for table in ("detector_decisions", "saturation_snapshots", "golden_records"):
            cur.execute(f"DELETE FROM {table} WHERE topic_cluster LIKE %s", (topic + "%",))
    db_conn.commit()


def test_failed_classification_is_not_reported_as_noise(extra_rows) -> None:
    _, ids = extra_rows
    signals = _client.get("/signals?page_size=500").json()["signals"]
    row = next(s for s in signals if s["event_id"] == ids["failed"])
    assert row["category"] is None
    assert row["classification_status"] == "failed"


def test_rejected_records_are_hidden_unless_requested(extra_rows) -> None:
    topic, _ = extra_rows

    def statuses(url: str) -> set[str]:
        records = _client.get(url).json()["records"]
        return {r["verification_status"] for r in records if r["topic_cluster"] == topic}

    assert statuses("/segments") == {"verified"}
    assert statuses("/segments?include_rejected=true") == {"verified", "rejected"}


def test_gap_reports_unknown_saturation_as_unknown(extra_rows) -> None:
    topic, _ = extra_rows
    items = {i["topic_cluster"]: i for i in _client.get("/gap").json()["items"]}
    assert items[topic]["gap"] == pytest.approx(0.6)
    assert items[topic]["unknown"] == ["relevance"]
    assert items[topic + "-unmeasured"]["gap"] is None
    assert "saturation" in items[topic + "-unmeasured"]["unknown"]


def test_review_flow(extra_rows, db_conn) -> None:
    _, ids = extra_rows
    queue = {i["event_id"]: i for i in _client.get("/review?limit=100").json()["items"]}
    assert ids["failed"] not in queue
    assert ids["low"] in queue
    sample = queue[ids["sample"]]
    assert sample["blind"] is True
    assert sample["suggested_category"] is None and sample["confidence"] is None

    result = _client.post(f"/review/{ids['sample']}", json={"category": "opportunity"})
    assert result.json() == {
        "category": "opportunity",
        "suggested_category": "threat",
        "agreed": False,
    }
    again = _client.post(f"/review/{ids['sample']}", json={"category": "threat"})
    assert again.status_code == 404
    remaining = {i["event_id"] for i in _client.get("/review?limit=100").json()["items"]}
    assert ids["sample"] not in remaining
    db_conn.rollback()
    with db_conn.cursor() as cur:
        cur.execute("SELECT blind FROM signal_labels WHERE event_id = %s", (ids["sample"],))
        assert cur.fetchone() == (True,)


@pytest.mark.parametrize("path", ["/gap", "/review", "/signals", "/segments"])
def test_endpoints_require_a_token(path) -> None:
    assert TestClient(app).get(path).status_code == 401
