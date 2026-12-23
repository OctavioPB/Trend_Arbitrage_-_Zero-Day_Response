"""Seeded synthetic benchmark for surge detectors.

    python -m evaluation.synthetic

Traffic has a known truth, so false alerts and detection delay can be measured
exactly. It shows how a formula behaves. It does not predict production results.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from predictive.surge_detector import DetectorConfig, cusum, load_config

BINS_PER_DAY = 288
_WARMUP = 12
_SURGE_AT = 150
_HORIZON = 24  # bins searched after a surge starts (2 hours)

Detector = Callable[[np.ndarray, float, float], np.ndarray]


@dataclass
class Score:
    false_alerts_per_day: float
    detected: float
    median_delay_minutes: float


def traffic(
    rng: np.random.Generator,
    days: int,
    rate_per_hour: float,
    drift: float = 0.0,
    surge: float = 1.0,
) -> np.ndarray:
    """Simulate signals per 5-minute bin, shape (days, bins).

    drift is the relative standard deviation of an hourly random rate; surge
    multiplies the rate from bin _SURGE_AT onward.
    """
    bins = BINS_PER_DAY + _WARMUP
    mean = np.full((days, bins), rate_per_hour / 12)
    if drift > 0:
        shape = 1 / drift**2
        mean *= np.repeat(rng.gamma(shape, 1 / shape, (days, bins // 12)), 12, axis=1)
    mean[:, _SURGE_AT:] *= surge
    return rng.poisson(mean)


def cusum_detector(config: DetectorConfig) -> Detector:
    """The production detector, given the true rate and drift."""

    def run(counts: np.ndarray, rate_per_hour: float, drift: float) -> np.ndarray:
        expected = rate_per_hour / 12 * (1 + config.drift_allowance * drift)
        return cusum(counts, expected, config.surge_factor, config.threshold)[1]

    return run


def mpi_detector(threshold: float = 0.72, positive_share: float = 0.5) -> Detector:
    """Vectorized copy of the MPI formula with default weights."""

    def rolling(x: np.ndarray, width: int) -> np.ndarray:
        total = np.cumsum(np.pad(x, ((0, 0), (1, 0))), axis=1)
        out = np.zeros(x.shape)
        out[:, width - 1 :] = total[:, width:] - total[:, :-width]
        return out

    def run(counts: np.ndarray, rate_per_hour: float, drift: float) -> np.ndarray:
        positive = np.random.default_rng(5).binomial(counts, positive_share)
        n, last = rolling(counts, 12), rolling(counts, 3)
        previous = np.zeros_like(last)
        previous[:, 3:] = last[:, :-3]
        velocity = np.where(
            previous == 0, (last > 0) * 1.0, np.clip(last / np.maximum(previous, 1) - 1, 0, 1)
        )
        score = (
            0.4 * np.minimum(n / rate_per_hour, 1)
            + 0.35 * velocity
            + 0.25 * rolling(positive, 12) / np.maximum(n, 1)
        )
        return (score >= threshold) & (n >= 3)

    return run


def evaluate(
    detector: Detector,
    rate_per_hour: float,
    drift: float = 0.0,
    surge: float = 3.0,
    days: int = 2000,
    seed: int = 11,
) -> Score:
    """Measure false alerts on steady traffic and delay on surging traffic."""
    rng = np.random.default_rng(seed)
    quiet = detector(traffic(rng, days, rate_per_hour, drift), rate_per_hour, drift)[:, _WARMUP:]
    started = quiet & ~np.pad(quiet, ((0, 0), (1, 0)))[:, :-1]

    surging = detector(traffic(rng, days, rate_per_hour, drift, surge), rate_per_hour, drift)
    after = surging[:, _SURGE_AT : _SURGE_AT + _HORIZON]
    hit = after.any(axis=1)
    delay = (after.argmax(axis=1)[hit] + 1) * 5
    return Score(
        float(started.sum(axis=1).mean()),
        float(hit.mean()),
        float(np.median(delay)) if hit.any() else float("nan"),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=2000)
    args = parser.parse_args()
    detectors = {"MPI 0.72": mpi_detector(), "CUSUM (config)": cusum_detector(load_config())}
    print("| Signals/hour | Drift | Detector | False alerts/day | 3x surges found | Median delay |")
    print("|---|---|---|---|---|---|")
    for rate in (5, 20, 60):
        for drift in (0.0, 0.25, 0.5):
            for name, detector in detectors.items():
                s = evaluate(detector, rate, drift, days=args.days)
                print(
                    f"| {rate} | {drift:.0%} | {name} | {s.false_alerts_per_day:.2f} "
                    f"| {s.detected:.0%} | {s.median_delay_minutes:.0f} min |"
                )


if __name__ == "__main__":
    main()
