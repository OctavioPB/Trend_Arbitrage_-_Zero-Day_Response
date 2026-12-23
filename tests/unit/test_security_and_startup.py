"""Regression tests for the security and startup problems found in the December 2026 audit."""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
import requests
import yaml
from fastapi.testclient import TestClient

import api.auth as auth
from api.main import app
from etl.tasks import deduplicator
from ingestion.dedup import SeenURLCache
from ingestion.producers import reddit_producer
from playbooks.actions import content_brief, slack_escalation

_ROOT = Path(__file__).resolve().parents[2]
_PUBLIC = {"/health", "/auth/token", "/auth/options", "/auth/demo-token"}


def _headers(scopes: list[str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {auth.create_access_token('t', scopes)}"}


class TestAccess:
    def test_every_other_route_rejects_anonymous_requests(self) -> None:
        client = TestClient(app, raise_server_exceptions=False)
        paths = app.openapi()["paths"]
        checked = 0
        for path, methods in paths.items():
            if path in _PUBLIC:
                continue
            for method in methods:
                url = re.sub(r"\{\w+\}", "x", path)
                body = {"json": {}} if method in ("post", "put") else {}
                response = client.request(method.upper(), url, **body)
                assert response.status_code == 401, (method, path, response.status_code)
                checked += 1
        assert checked >= 20

    def test_demo_login_is_off_by_default(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("DEMO_LOGIN_ENABLED", raising=False)
        client = TestClient(app)
        assert client.get("/auth/demo-token").status_code == 404
        assert client.get("/auth/options").json() == {"demo_login": False}

    def test_demo_visitor_cannot_make_keys_or_delete_data(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("DEMO_LOGIN_ENABLED", "true")
        client = TestClient(app)
        assert client.get("/auth/options").json() == {"demo_login": True}
        token = client.get("/auth/demo-token").json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        key = {"owner": "x", "scopes": ["read:signals"]}
        assert client.post("/auth/keys", json=key, headers=headers).status_code == 403
        assert client.delete("/demo/reset", headers=headers).status_code == 403

    def test_write_scope_alone_is_not_admin(self) -> None:
        response = TestClient(app).delete("/demo/reset", headers=_headers(["write:alerts"]))
        assert response.status_code == 403


class TestSigningKey:
    @pytest.mark.parametrize(
        "value",
        [
            "",
            "short",
            "REPLACE_WITH_RANDOM_HEX_32_BYTES",
            "insecure-dev-secret-change-me-in-production",
        ],
    )
    def test_unsafe_values_are_replaced_with_a_random_key(
        self, value: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("API_SECRET_KEY", value)
        first, second = auth._load_secret_key(), auth._load_secret_key()
        assert first != value and first != second and len(first) == 64

    def test_a_real_key_is_used(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("API_SECRET_KEY", "a1" * 32)
        assert auth._load_secret_key() == "a1" * 32


@pytest.mark.parametrize(
    ("action", "variable"),
    [
        (slack_escalation, "SLACK_WEBHOOK_URL"),
        (content_brief, "CONTENT_BRIEF_WEBHOOK_URL"),
    ],
)
class TestWebhookStaysSecret:
    URL = "https://hooks.example.com/services/T0/SECRET"

    def test_dry_run(self, action, variable, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv(variable, self.URL)
        result = action.execute({}, {"mpi_score": 0.95}, dry_run=True)
        assert result["success"] is True
        assert "SECRET" not in json.dumps(result)

    def test_failure(
        self, action, variable, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        monkeypatch.setenv(variable, self.URL)
        response = requests.Response()
        response.status_code, response.url = 404, self.URL
        with patch.object(action.requests, "post", return_value=response):
            result = action.execute({}, {"mpi_score": 0.95}, dry_run=False)
        assert result["error"] == "HTTPError (HTTP 404)"
        assert "SECRET" not in json.dumps(result) + caplog.text


class TestRepeats:
    def test_reddit_posts_are_published_once(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("REDIS_URL", raising=False)
        post = SimpleNamespace(
            id="p1", title="t", selftext="", created_utc=1, permalink="/x", author="a", score=1,
            upvote_ratio=1, num_comments=0, link_flair_text=None,
        )  # fmt: skip
        producer = object.__new__(reddit_producer.RedditProducer)
        producer._reddit = SimpleNamespace(
            subreddit=lambda _name: SimpleNamespace(new=lambda limit: [post])
        )
        producer._producer, producer._seen = MagicMock(), SeenURLCache(prefix="reddit")
        with patch.object(reddit_producer, "publish_with_retry") as publish:
            producer._poll_subreddit("x")
            producer._poll_subreddit("x")
            assert publish.call_count == 1

    def test_failed_publish_is_tried_again(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("REDIS_URL", raising=False)
        producer = object.__new__(reddit_producer.RedditProducer)
        post = SimpleNamespace(id="p1")
        producer._reddit = SimpleNamespace(
            subreddit=lambda _name: SimpleNamespace(new=lambda limit: [post])
        )
        producer._producer, producer._seen = MagicMock(), SeenURLCache(prefix="reddit")
        with (
            patch.object(producer, "_build_event"),
            patch.object(reddit_producer, "publish_with_retry", side_effect=RuntimeError),
            pytest.raises(RuntimeError),
        ):
            producer._poll_subreddit("x")
        assert not producer._seen.is_seen("p1")

    def test_filter_keeps_first_copy_in_order(self) -> None:
        events = [{"event_id": i, "n": n} for n, i in enumerate("abacb")]
        with patch.object(deduplicator, "_query_existing_ids", return_value={"c"}):
            assert deduplicator.filter_new_events(events) == [
                {"event_id": "a", "n": 0},
                {"event_id": "b", "n": 1},
            ]


class TestContainers:
    def test_host_addresses_never_reach_containers(self) -> None:
        compose = (_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        for name in ("POSTGRES_DSN", "KAFKA_BOOTSTRAP_SERVERS", "REDIS_URL"):
            assert f"${{{name}" not in compose

    def test_streaming_image_versions_are_quoted(self) -> None:
        dockerfile = (_ROOT / "Dockerfile.streaming").read_text(encoding="utf-8")
        installs = [line for line in dockerfile.splitlines() if ">=" in line and "#" not in line]
        assert installs and all(line.strip().startswith('"') for line in installs)
        assert '"requests>=' in dockerfile

    def test_kafka_client_stays_on_a_supported_version(self) -> None:
        for name in ("requirements.txt", "Dockerfile.streaming", "docker-compose.yml"):
            assert "kafka-python>=2.1.0,<3" in (_ROOT / name).read_text(encoding="utf-8"), name

    def test_topic_script_reaches_the_shell_in_one_piece(self) -> None:
        compose = yaml.safe_load((_ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
        command = compose["services"]["kafka-init"]["command"]
        assert isinstance(command, list) and len(command) == 1
        for topic in ("raw_signals", "enriched_signals", "golden_record_ready", "mpi_update"):
            assert f"create {topic} " in command[0]
