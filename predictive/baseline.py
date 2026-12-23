"""Normal traffic level of a topic, estimated from hourly history.

The rate is a Gamma-Poisson estimate: a new topic starts at a prior rate and moves
toward its own history as hours accumulate. Hours in which the system was running but
the topic was silent count as zeros, so quiet topics get low baselines. The most
recent hours are left out by the caller, so a surge cannot raise its own baseline.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from predictive.surge_detector import DetectorConfig

_DEFAULT_DRIFT = 0.25
_MAX_DRIFT = 1.0
_MIN_HOURS_FOR_DRIFT = 24
_MIN_SIGNALS_FOR_DRIFT = 20
_MIN_HOURS_FOR_DAILY_CYCLE = 72
_CYCLE_SHRINKAGE = 20.0


def hour_index(moment: datetime) -> int:
    return int(moment.timestamp() // 3600)


@dataclass
class Baseline:
    rate_per_hour: float
    drift: float
    history_hours: int
    daily_cycle: list[float] = field(default_factory=lambda: [1.0] * 24)

    def expected_per_bin(self, bin_starts: Iterable[datetime], bin_minutes: int) -> list[float]:
        """Average signals expected in each bin, following the daily cycle (UTC)."""
        per_bin = self.rate_per_hour * bin_minutes / 60
        return [per_bin * self.daily_cycle[hour_index(t) % 24] for t in bin_starts]


class History:
    """Hourly signal counts per cluster over the baseline period."""

    def __init__(self) -> None:
        self.by_cluster: dict[str, Counter[int]] = {}
        self.active_hours: Counter[int] = Counter()

    def add(self, cluster: str, hour: int, count: int = 1) -> None:
        self.by_cluster.setdefault(cluster, Counter())[hour] += count
        self.active_hours[hour] += count

    def mark_active(self, hour: int, count: int = 0) -> None:
        """Record that the system was collecting, even if no topic was active."""
        self.active_hours[hour] += count

    def window(self, start: datetime, end: datetime) -> History:
        """Copy containing only whole hours in [start, end)."""
        first, last = hour_index(start), hour_index(end)
        out = History()
        for hour, n in self.active_hours.items():
            if first <= hour < last:
                out.active_hours[hour] = n
        for cluster, hours in self.by_cluster.items():
            kept = Counter({h: n for h, n in hours.items() if first <= h < last})
            if kept:
                out.by_cluster[cluster] = kept
        return out

    def daily_cycle(self) -> list[float]:
        """Relative activity per hour of day across all topics, pulled toward 1."""
        hours = self.active_hours
        total = sum(sum(c.values()) for c in self.by_cluster.values())
        if len(hours) < _MIN_HOURS_FOR_DAILY_CYCLE or total == 0:
            return [1.0] * 24
        mean = total / len(hours)
        seen, observed = Counter(h % 24 for h in hours), Counter()
        for counts in self.by_cluster.values():
            for hour, n in counts.items():
                observed[hour % 24] += n
        factors = [
            (observed[h] + _CYCLE_SHRINKAGE) / (mean * seen[h] + _CYCLE_SHRINKAGE)
            for h in range(24)
        ]
        return [min(4.0, max(0.25, f)) for f in factors]

    def baseline(
        self, cluster: str, config: DetectorConfig, cycle: list[float] | None = None
    ) -> Baseline:
        cycle = cycle or self.daily_cycle()
        counts = self.by_cluster.get(cluster, Counter())
        hours = len(self.active_hours)
        exposure = sum(cycle[h % 24] for h in self.active_hours)
        total = sum(counts.values())
        strength = config.prior_strength_hours
        rate = (config.prior_rate_per_hour * strength + total) / (strength + exposure)
        rate = max(rate, config.min_rate_per_hour)

        drift = _DEFAULT_DRIFT
        if hours >= _MIN_HOURS_FOR_DRIFT and total >= _MIN_SIGNALS_FOR_DRIFT:
            # Variation beyond what a constant Poisson rate would produce.
            expected = {h: rate * cycle[h % 24] for h in self.active_hours}
            excess = sum((counts[h] - m) ** 2 - m for h, m in expected.items())
            drift = math.sqrt(max(0.0, excess) / sum(m * m for m in expected.values()))
        return Baseline(rate, min(drift, _MAX_DRIFT), hours, cycle)


def baseline_period(now: datetime, config: DetectorConfig) -> tuple[datetime, datetime]:
    """Start and end of the history used for a baseline at time now."""
    end = now - timedelta(hours=config.lookback_hours)
    return end - timedelta(days=config.baseline_days), end
