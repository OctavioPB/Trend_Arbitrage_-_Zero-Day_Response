"""Unit tests for spending guards, recommended actions, duplicates and clustering."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from etl.tasks.near_duplicates import mark_duplicates, minhash, similarity
from etl.tasks.topic_assigner import Cluster, assign_to_clusters
from playbooks.engine import PlaybookEngine
from playbooks.guards import spend_block_reason
from predictive.golden_record_generator import _make_recommended_action, is_threat_led
from predictive.verification import verify
from tests.fakes import FakeProvider, verification

SAFE = {
    "topic_cluster": "ev-charging",
    "mpi_score": 0.95,
    "verification_status": "verified",
    "evidence": {
        "direction": 0.8,
        "independent_authors": 6,
        "sources": ["news", "reddit"],
        "needs_review": False,
        "verification": {"verdict": "opportunity"},
    },
}


def _with(**evidence: object) -> dict:
    return {**SAFE, "evidence": {**SAFE["evidence"], **evidence}}


class TestSpendGuard:
    def test_safe_record_is_allowed(self) -> None:
        assert spend_block_reason(SAFE, {}) is None

    @pytest.mark.parametrize(
        "record",
        [
            {"topic_cluster": "x", "mpi_score": 1.0},
            {**SAFE, "verification_status": "unverified"},
            {**SAFE, "verification_status": "rejected"},
            _with(direction=-0.4),
            _with(direction=0),
            _with(verification={"verdict": "threat"}),
            _with(verification={}),
            _with(needs_review=True),
            _with(independent_authors=2),
            _with(sources=["reddit"]),
        ],
    )
    def test_anything_less_is_blocked(self, record: dict) -> None:
        assert spend_block_reason(record, {}) is not None

    @pytest.mark.parametrize("dry_run", [True, False])
    def test_engine_never_calls_bid_action_for_threats(self, dry_run: bool) -> None:
        with patch("playbooks.actions.bid_adjustment.execute") as execute:
            (result,) = PlaybookEngine(dsn="unused")._execute_actions(
                [{"type": "bid_adjustment"}], _with(direction=-1.0), dry_run
            )
        execute.assert_not_called()
        assert result.success is False
        assert "Blocked" in result.detail


class TestRecommendedAction:
    def test_threat_never_gets_buying_advice(self) -> None:
        for evidence in (
            {"direction": -1.0},
            {"direction": 1, "verification": {"verdict": "threat"}},
        ):
            assert is_threat_led(evidence)
            text = _make_recommended_action("battery recall", 0.99, evidence, "verified")
            assert "acquisition" not in text
            assert "Do not increase bids" in text

    def test_rejected_cluster_says_do_not_act(self) -> None:
        evidence = {"direction": 1, "verification": {"verdict": "manipulated"}}
        assert _make_recommended_action("x", 0.99, evidence, "rejected").startswith("Do not act")

    def test_unverified_is_marked_for_review(self) -> None:
        text = _make_recommended_action("x", 0.95, {"direction": 1}, "unverified")
        assert text.startswith("Review first")


class TestVerify:
    SIGNALS = [{"raw_text": "a"}, {"raw_text": "b"}]

    def _status(self, **over: object) -> str:
        provider = FakeProvider(lambda *_: verification(**over))
        return verify("t", self.SIGNALS, provider)[0]

    def test_statuses(self) -> None:
        assert self._status() == "verified"
        assert self._status(verdict="threat") == "verified"
        assert self._status(verdict="manipulated") == "rejected"
        assert self._status(supporting_signals=[99]) == "unverified"

    def test_failure_is_unverified_not_an_error(self) -> None:
        assert verify("t", self.SIGNALS, FakeProvider(lambda *_: "garbage")) == ("unverified", None)


class TestNearDuplicates:
    ARTICLE = (
        "Acme Corp announced today that it will recall forty thousand electric scooters after "
        "reports that the battery may overheat while charging overnight in small apartments"
    )

    def test_edited_copies_match_and_other_text_does_not(self) -> None:
        copy = self.ARTICLE + " https://example.com/x"
        other = "The city council voted on Tuesday to extend library opening hours during summer"
        assert similarity(minhash(self.ARTICLE), minhash(copy)) == 1.0
        assert similarity(minhash(self.ARTICLE), minhash(other)) < 0.2

    def test_thirty_copies_point_at_one_original(self) -> None:
        signals = [{"event_id": str(i), "raw_text": self.ARTICLE} for i in range(30)]
        mark_duplicates(signals, [])
        assert signals[0]["duplicate_of"] is None
        assert {s["duplicate_of"] for s in signals[1:]} == {"0"}

    def test_short_texts_are_never_duplicates(self) -> None:
        signals = [{"event_id": str(i), "raw_text": "lol same"} for i in range(3)]
        mark_duplicates(signals, [])
        assert all(s["duplicate_of"] is None for s in signals)

    def test_retried_signal_is_not_its_own_copy(self) -> None:
        signal = {"event_id": "a", "raw_text": self.ARTICLE}
        mark_duplicates([signal], [("a", minhash(self.ARTICLE))])
        assert signal["duplicate_of"] is None


class TestClustering:
    def test_join_open_and_name_collision(self) -> None:
        signals = [
            {"topic_tags": ["ev-charging"]},
            {"topic_tags": ["electric-chargers"]},
            {"topic_tags": ["ev-charging"]},
        ]
        clusters = assign_to_clusters(signals, [[1, 0], [0.95, 0.1], [0, 1]], [], 0.8)
        assert [s["topic_cluster"] for s in signals] == [
            "ev-charging",
            "ev-charging",
            "ev-charging-2",
        ]
        assert len(clusters) == 2

    def test_renaming_does_not_change_the_key(self) -> None:
        import numpy as np

        known = Cluster("ev-charging", np.array([1.0, 0.0]), 5, "Renamed by a person")
        signal = {"topic_tags": ["something-else"]}
        assign_to_clusters([signal], [[1, 0]], [known], 0.8)
        assert signal["topic_cluster"] == "ev-charging"
