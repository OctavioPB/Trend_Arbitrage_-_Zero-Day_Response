"""Surge detection with a Poisson CUSUM.

Evidence is accumulated over 5-minute bins and an alert is raised only when it is
strong enough:

    S_t = max(0, S_(t-1) + x_t * ln(k) - m * (k - 1))        alert when S_t >= h

    x_t  signals in the bin          k  surge factor to detect (3 = a tripling)
    m    expected signals per bin    h  evidence required

Real traffic drifts from hour to hour. Testing against the average rate would report
that drift as a surge, so m is the upper end of the normal range:

    m = average * (1 + drift_allowance * drift)

where drift is the relative hour-to-hour variation measured by predictive.baseline.
"""

from __future__ import annotations

import json
import logging
import math
import os
from pathlib import Path

import numpy as np
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

VERSION = "cusum-1"


class DetectorConfig(BaseModel):
    """Settings in config/detector.json. Reloaded on every evaluation."""

    surge_factor: float = Field(default=3.0, gt=1.0)
    threshold: float = Field(default=5.0, gt=0.0)
    drift_allowance: float = Field(default=1.0, ge=0.0)
    min_signals: int = Field(default=4, ge=1)
    bin_minutes: int = Field(default=5, ge=1)
    lookback_hours: int = Field(default=6, ge=1)
    alert_recency_minutes: int = Field(default=15, ge=5)
    baseline_days: int = Field(default=7, ge=1)
    prior_rate_per_hour: float = Field(default=1.0, gt=0.0)
    prior_strength_hours: float = Field(default=6.0, gt=0.0)
    min_rate_per_hour: float = Field(default=0.5, gt=0.0)

    @property
    def bins(self) -> int:
        return self.lookback_hours * 60 // self.bin_minutes


def load_config() -> DetectorConfig:
    """Load detector settings, falling back to defaults if the file is unusable."""
    path = Path(os.environ.get("DETECTOR_CONFIG_PATH", "config/detector.json"))
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return DetectorConfig(**{k: v for k, v in raw.items() if not k.startswith("_")})
    except FileNotFoundError:
        logger.warning("%s not found — using detector defaults", path)
    except (ValueError, TypeError) as exc:
        logger.error("Invalid detector config, using defaults: %s", exc)
    return DetectorConfig()


def cusum(
    counts: np.ndarray, expected: np.ndarray | float, factor: float, threshold: float
) -> tuple[np.ndarray, np.ndarray]:
    """Run the CUSUM along the last axis.

    Args:
        counts:    Signals per bin, shape (..., bins).
        expected:  Expected signals per bin, broadcastable to counts.
        factor:    Surge factor k.
        threshold: Evidence h needed to alert. The sum restarts after an alert.

    Returns:
        (evidence before any restart, alert flags), both shaped like counts.
    """
    counts = np.asarray(counts, dtype=float)
    steps = counts * math.log(factor) - np.broadcast_to(expected, counts.shape) * (factor - 1)
    evidence = np.empty_like(counts)
    alerts = np.zeros(counts.shape, dtype=bool)
    state = np.zeros(counts.shape[:-1])
    for t in range(counts.shape[-1]):
        state = np.maximum(0.0, state + steps[..., t])
        evidence[..., t] = state
        alerts[..., t] = state >= threshold
        state = np.where(alerts[..., t], 0.0, state)
    return evidence, alerts


def surge_probability(evidence: float, threshold: float) -> float:
    """Map evidence to 0-1, with 0.5 at the alert threshold.

    The CUSUM value is a log-likelihood ratio, so this is the posterior probability
    of a surge when the prior odds equal exp(-threshold). It ranks topics. It has not
    been calibrated against real outcomes.
    """
    return 1.0 / (1.0 + math.exp(min(700.0, threshold - evidence)))
