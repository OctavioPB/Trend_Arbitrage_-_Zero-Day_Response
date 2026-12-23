"""Unit tests for replay, classifier metrics, calibration and the Arbitrage Gap."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from etl import calibration
from evaluation.classifier_eval import fit_calibration, metrics
from evaluation.clustering import pair_scores
from evaluation.replay import Alert, notice_time, replay, report, score, shortfalls
from ingestion.saturation import gdelt_volume
from predictive.arbitrage_gap import compute_gap
from predictive.surge_detector import DetectorConfig

T0 = datetime(2026, 6, 1, tzinfo=timezone.utc)


def _signal(i: int, minute: float, delay: float = 0, **over: object) -> dict:
    at = T0 + timedelta(minutes=minute)
    return {
        "event_id": f"{i:05d}",
        "source": "reddit",
        "author": f"a{i}",
        "category": "opportunity",
        "confidence": 0.9,
        "sentiment": "neutral",
        "urgency": "low",
        "topic_cluster": "t",
        "duplicate_of": None,
        "event_time": at,
        "available_at": at + timedelta(minutes=delay),
        **over,
    }


def _quiet_then_surge(delay: float = 0) -> list[dict]:
    quiet = [_signal(i, i * 30) for i in range(96)]  # 2 per hour for 48 hours
    return quiet + [_signal(1000 + i, 2880 + i * 2, delay) for i in range(20)]


class TestReplay:
    def test_finds_the_surge_and_is_repeatable(self) -> None:
        first = replay(_quiet_then_surge(), DetectorConfig())
        assert first == replay(_quiet_then_surge()[::-1], DetectorConfig())
        (alert,) = [a for a in first["cusum"] if a.at >= T0 + timedelta(hours=48)]
        assert alert.at <= T0 + timedelta(hours=48, minutes=30)

    def test_never_uses_a_signal_before_it_was_available(self) -> None:
        alerts = replay(_quiet_then_surge(delay=40), DetectorConfig())["cusum"]
        assert all(
            a.at >= T0 + timedelta(hours=48, minutes=40)
            for a in alerts
            if a.at >= T0 + timedelta(hours=48)
        )

    def test_score(self) -> None:
        reference = {"early": T0, "missed": T0, "never-news": None}
        alerts = [
            Alert("early", T0 - timedelta(minutes=90)),
            Alert("never-news", T0),
            Alert("not-checked", T0),
        ]
        s = score(alerts, reference, days=2)
        assert (s["precision"], s["recall"], s["false_alerts_per_day"]) == (0.5, 0.5, 0.5)
        assert s["median_lead_minutes"] == 90

    def test_refuses_a_verdict_on_little_data(self) -> None:
        assert len(shortfalls(3, 2)) == 2
        assert shortfalls(30, 25) == []
        assert "NO VERDICT" in report(_quiet_then_surge(), {})

    def test_notice_time(self) -> None:
        points = [(T0 + timedelta(hours=h), v) for h, v in enumerate([1, 1, 1, 1, 6, 10, 8])]
        assert notice_time(points) == T0 + timedelta(hours=4)
        assert notice_time([(T0, 1.0), (T0, 1.2)]) is None


class TestCalibration:
    def test_isotonic_is_non_decreasing_and_corrects_overconfidence(self) -> None:
        rng = np.random.default_rng(1)
        confidence = rng.choice([0.7, 0.8, 0.9, 0.95], 2000)
        correct = (rng.random(2000) < confidence - 0.2).astype(float)
        _, y = calibration.fit_isotonic(confidence, correct)
        assert y == sorted(y)
        assert y[-1] == pytest.approx(0.75, abs=0.06)

    def test_fit_reduces_held_out_error(self) -> None:
        rng = np.random.default_rng(2)
        labels, predictions = [], []
        for i in range(400):
            c = float(rng.choice([0.7, 0.8, 0.9, 0.95]))
            right = rng.random() < c - 0.3
            labels.append(
                {"category": "noise" if right else "threat", "in_sample": True, "event_id": str(i)}
            )
            predictions.append(("noise", c))
        fitted, _ = fit_calibration(labels, predictions, "m")
        assert fitted["error_after"] < fitted["error_before"]
        assert fit_calibration(labels[:50], predictions[:50], "m")[0] is None

    def test_ignored_after_model_or_prompt_change(self, tmp_path, monkeypatch) -> None:
        path = tmp_path / "c.json"
        monkeypatch.setenv("CALIBRATION_PATH", str(path))
        data = {"model": "m", "prompt": calibration.prompt_fingerprint(), "review_below": 0.8}
        path.write_text(json.dumps(data))
        assert calibration.load_calibration("m")
        assert calibration.load_calibration("other") is None
        assert calibration.review_threshold(0.6) == 0.8
        path.write_text(json.dumps({**data, "prompt": "old"}))
        assert calibration.load_calibration("m") is None
        assert calibration.review_threshold(0.6) == 0.6

    def test_cutoff_limits_unreviewed_errors(self) -> None:
        confidence = np.repeat([0.7, 0.9], 200)
        correct = np.concatenate([np.tile([1.0, 0.0], 100), np.ones(200)])
        assert calibration.review_cutoff(confidence, correct, 0.05) == 0.9
        assert calibration.review_cutoff(confidence, correct * 0, 0.05) > 1


def test_metrics_count_failed_answers_as_wrong() -> None:
    m = metrics(["threat", "noise"], [None, ("noise", 0.9)])
    assert (m["accuracy"], m["failed"], m["threat_recall"], m["noise_recall"]) == (0.5, 1, 0, 1)


def test_pair_scores() -> None:
    assert pair_scores("aabb", "xxyy") == (1.0, 1.0)
    assert pair_scores("aabb", "xxxx") == (pytest.approx(1 / 3), 1.0)
    assert pair_scores("aabb", "wxyz") == (1.0, 0.0)


class TestGap:
    def test_unknown_saturation_is_never_an_empty_market(self) -> None:
        g = compute_gap(0.9, 1.0, None)
        assert g["gap"] is None and g["unknown"] == ["saturation"]

    def test_crowded_topics_rank_lower(self) -> None:
        assert compute_gap(0.9, 1.0, 0.1)["gap"] > compute_gap(0.9, 1.0, 0.9)["gap"]
        assert compute_gap(0.9, None, 0.5)["unknown"] == ["relevance"]

    @pytest.mark.parametrize(
        ("status", "body", "expected"),
        [(429, None, None), (200, {}, None), (200, {"timeline": []}, 0.0)],
    )
    def test_gdelt_failure_differs_from_no_coverage(self, status, body, expected) -> None:
        response = MagicMock(status_code=status, json=lambda: body)
        with patch.object(gdelt_volume.requests, "get", return_value=response):
            assert gdelt_volume.coverage_volume("ev charging") == expected
