"""Unit tests for baseline, surge detection, evidence and the shared snapshot."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from etl.tagging import normalize_tag, primary_topic
from evaluation.synthetic import cusum_detector, evaluate, mpi_detector
from predictive.baseline import History, hour_index
from predictive.detection import evaluate_snapshot, mpi_grid
from predictive.evidence import direction_score, summarize
from predictive.surge_detector import DetectorConfig, cusum, surge_probability

NOW = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
CFG = DetectorConfig()


def _signal(minutes_ago: float, i: int = 0, **over: object) -> dict:
    return {
        "event_id": f"e{i}",
        "event_time": NOW - timedelta(minutes=minutes_ago),
        "topic_cluster": "ev-charging",
        "category": "opportunity",
        "confidence": 0.9,
        "sentiment": "positive",
        "urgency": "high",
        "source": "reddit",
        "author": f"user{i}",
        "duplicate_of": None,
        **over,
    }


def _history(rate: int = 0, hours: int = 168) -> History:
    h = History()
    end = hour_index(NOW) - 6
    for hour in range(end - hours, end):
        h.mark_active(hour)
        if rate:
            h.add("ev-charging", hour, rate)
    return h


def _run(signals: list[dict], history: History, detector: str = "cusum") -> list[dict]:
    return evaluate_snapshot(signals, history, NOW, CFG, lambda _t: 10.0, detector=detector)


class TestTagging:
    @pytest.mark.parametrize(
        "raw",
        ["Electric Vehicles", "electric_vehicles", " electric  vehicles ", "#Electric-Vehicles"],
    )
    def test_variants_become_one_tag(self, raw: str) -> None:
        assert normalize_tag(raw) == "electric-vehicles"

    def test_accents_are_kept(self) -> None:
        assert normalize_tag("Autos Eléctricos") == "autos-eléctricos"

    def test_assigned_cluster_wins_over_tag(self) -> None:
        assert primary_topic({"topic_cluster": "a", "topic_tags": ["B"]}) == "a"
        assert primary_topic({"topic_tags": ["B C"]}) == "b-c"


class TestSyntheticAcceptance:
    """Acceptance criteria of phase R3. The generator is seeded, so results are stable."""

    @pytest.mark.parametrize("rate", [5, 20, 60])
    @pytest.mark.parametrize("drift", [0.0, 0.25, 0.5])
    def test_at_most_one_false_alert_per_day(self, rate: float, drift: float) -> None:
        score = evaluate(cusum_detector(CFG), rate, drift, days=500)
        assert score.false_alerts_per_day <= 1.0

    def test_finds_tripling_quickly_at_twenty_per_hour(self) -> None:
        score = evaluate(cusum_detector(CFG), 20, days=500)
        assert score.detected >= 0.95
        assert score.median_delay_minutes <= 20

    def test_far_fewer_false_alerts_than_mpi(self) -> None:
        mpi = evaluate(mpi_detector(), 20, days=500).false_alerts_per_day
        assert mpi > 20 * evaluate(cusum_detector(CFG), 20, days=500).false_alerts_per_day


class TestCusum:
    def test_silence_lets_evidence_fade(self) -> None:
        path, alerts = cusum(np.array([3, 0, 0, 0, 0, 0]), 0.5, 3.0, 5.0)
        assert not alerts.any()
        assert path[-1] == 0.0

    def test_probability_is_half_at_threshold(self) -> None:
        assert surge_probability(5.0, 5.0) == pytest.approx(0.5)
        assert surge_probability(9.0, 5.0) > 0.95


class TestBaseline:
    def test_silent_hours_lower_the_rate(self) -> None:
        assert _history().baseline("new-topic", CFG).rate_per_hour == CFG.min_rate_per_hour

    def test_without_history_the_prior_is_used(self) -> None:
        assert History().baseline("x", CFG).rate_per_hour == CFG.prior_rate_per_hour

    def test_learns_a_steady_rate(self) -> None:
        base = _history(rate=10).baseline("ev-charging", CFG)
        assert base.rate_per_hour == pytest.approx(10, rel=0.05)
        assert base.drift == 0.0

    def test_learns_the_daily_cycle(self) -> None:
        h = History()
        for hour in range(240):
            h.add("t", hour, 20 if hour % 24 < 12 else 2)
        cycle = h.daily_cycle()
        assert cycle[3] > 3 * cycle[18]


class TestSnapshot:
    def test_surge_on_new_topic_alerts(self) -> None:
        (r,) = _run([_signal(i * 2, i) for i in range(8)], _history())
        assert r["alert"] is True
        assert r["surge"]["probability"] > 0.5

    def test_normal_traffic_does_not_alert(self) -> None:
        signals = [_signal(i * 6 + 1, i) for i in range(59)]
        (r,) = _run(signals, _history(rate=10))
        assert r["alert"] is False

    def test_copies_do_not_create_a_surge(self) -> None:
        signals = [_signal(5, 0), _signal(20, 1), _signal(40, 2)]
        signals += [_signal(3, 10 + i, duplicate_of="e0") for i in range(30)]
        (r,) = _run(signals, _history(rate=2))
        assert r["alert"] is False
        assert r["evidence"]["signals"] == 3
        assert r["evidence"]["largest_spread"] == 31

    def test_detector_setting_selects_who_alerts(self) -> None:
        signals = [_signal(i * 2, i) for i in range(8)]
        for detector in ("mpi", "cusum"):
            (r,) = _run(signals, _history(), detector)
            assert r["alert"] == (r["mpi_alert"] if detector == "mpi" else r["surge"]["alert"])

    def test_same_input_gives_same_output_in_any_order(self) -> None:
        signals = [_signal(i * 3, i) for i in range(12)]
        assert _run(signals, _history(2)) == _run(signals[::-1], _history(2))


class TestEvidence:
    def test_angry_post_about_competitor_counts_as_opportunity(self) -> None:
        s = [_signal(1, i, sentiment="negative", sentiment_target="competitor") for i in range(3)]
        assert direction_score(s) == 1.0

    def test_threats_make_direction_negative(self) -> None:
        s = [_signal(1, i, category="threat") for i in range(3)] + [_signal(1, 9)]
        assert direction_score(s) == pytest.approx(-0.5)

    def test_many_accounts_with_same_text_need_review(self) -> None:
        s = [_signal(1, 0)] + [_signal(1, i, duplicate_of="e0") for i in range(1, 50)]
        out = summarize(s)
        assert out["needs_review"] is True
        assert out["signals"] == 1

    def test_syndicated_news_is_not_suspicious(self) -> None:
        s = [_signal(1, 0, source="news")]
        s += [_signal(1, i, source="news", duplicate_of="e0") for i in range(1, 30)]
        assert summarize(s)["needs_review"] is False

    def test_one_dominant_author_needs_review(self) -> None:
        assert summarize([_signal(1, i, author="same") for i in range(5)])["needs_review"] is True

    def test_deleted_authors_are_not_independent(self) -> None:
        s = [_signal(1, i, author="[deleted]") for i in range(5)]
        assert summarize(s)["independent_authors"] == 0


# ── heat map ──────────────────────────────────────────────────────────────────


def _grid_signal(minutes_ago: float, topic: str = "ev", **extra) -> dict:
    return {
        "event_time": NOW - timedelta(minutes=minutes_ago),
        "topic_cluster": topic,
        "category": "opportunity",
        "sentiment": "positive",
        "source": "reddit",
        **extra,
    }


def _grid(signals: list[dict]) -> list[dict]:
    return mpi_grid(signals, NOW, lambda _t: 10.0)


def test_current_heat_map_cell_is_the_score_that_decides() -> None:
    signals = [_grid_signal(m) for m in (2, 4, 9, 17, 22, 41, 58)]
    decision = evaluate_snapshot(signals, History(), NOW, CFG, lambda _t: 10.0)[0]
    assert _grid(signals)[-1]["score"] == decision["mpi_score"]


def test_heat_map_does_not_score_topics_with_too_few_signals() -> None:
    cells = _grid([_grid_signal(2)])
    assert {c["score"] for c in cells} == {None}
    assert sum(c["signal_count"] for c in cells) == 1


def test_heat_map_score_does_not_depend_on_other_topics() -> None:
    quiet = [_grid_signal(m, "quiet") for m in (3, 20, 40)]
    busy = [_grid_signal(m / 2, "busy") for m in range(100)]
    alone = _grid(quiet)
    assert [c for c in _grid(quiet + busy) if c["topic_cluster"] == "quiet"] == alone


def test_heat_map_counts_each_signal_once_and_skips_copies() -> None:
    signals = [_grid_signal(m) for m in (1, 5, 10, 30, 59, 70)]
    signals.append(_grid_signal(6, duplicate_of="x"))
    cells = _grid(signals)
    assert sum(c["signal_count"] for c in cells) == 5  # the 70-minute one is off screen
    assert len({c["time_bucket"] for c in cells}) == len(cells)


def test_past_heat_map_cells_ignore_later_signals() -> None:
    old = [_grid_signal(m) for m in (45, 47, 50)]
    slot = _grid(old)[3]
    later = _grid(old + [_grid_signal(1) for _ in range(20)])[3]
    assert later == slot
