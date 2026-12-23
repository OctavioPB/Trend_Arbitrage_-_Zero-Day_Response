"""Replay stored signals through both detectors, exactly as they would have arrived.

    python -m evaluation.replay                      # alerts only
    python -m evaluation.replay --fetch-reference    # also look up when the news noticed
    python -m evaluation.replay --reference evaluation/data/reference.json

A signal becomes visible at enriched_at, never earlier, so results cannot use data the
live system did not have. Precision, recall and lead time need a reference: the moment
each topic became widely covered. --fetch-reference takes it from GDELT news volume and
sends topic names (nothing else) to that service.

The same data and settings always produce the same report.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg2
import psycopg2.extras

from ingestion.saturation.gdelt_volume import fetch_timeline
from predictive.baseline import History, baseline_period, hour_index
from predictive.detection import (
    CLUSTER_SQL,
    EVENT_TIME_SQL,
    evaluate_snapshot,
    mpi_threshold,
)
from predictive.mpi_archiver import _FALLBACK_BASELINE, _MIN_ROWS_FOR_BASELINE
from predictive.surge_detector import DetectorConfig, load_config

MIN_DAYS = 14
MIN_EVENTS = 20
DETECTORS = ("mpi", "cusum")
_STEP = timedelta(minutes=5)
_EPISODE_GAP = timedelta(hours=6)  # alerts closer than this belong to one episode
# An alert counts as correct if the news noticed within this range around it.
_BEFORE, _AFTER = timedelta(hours=48), timedelta(hours=6)


@dataclass(frozen=True)
class Alert:
    topic: str
    at: datetime


def replay(
    signals: list[dict], config: DetectorConfig, threshold: float = 0.72, window_minutes: int = 60
) -> dict[str, list[Alert]]:
    """Run both detectors every 5 minutes and return where each alert episode began.

    Args:
        signals: Every classified signal, noise included, with event_time, available_at,
                 topic_cluster, category and duplicate_of.
    """
    arrivals = sorted(signals, key=lambda s: (s["available_at"], s["event_id"]))
    alerts: dict[str, list[Alert]] = {d: [] for d in DETECTORS}
    if not arrivals:
        return alerts

    history = History()
    recent: deque[dict] = deque()
    window_counts: dict[str, deque] = defaultdict(deque)
    last_alert: dict[tuple[str, str], datetime] = {}
    lookback = timedelta(hours=config.lookback_hours)
    seconds = _STEP.total_seconds()
    now = datetime.fromtimestamp(
        math.ceil(arrivals[0]["available_at"].timestamp() / seconds) * seconds, tz=timezone.utc
    )
    end = arrivals[-1]["available_at"] + _STEP
    i = 0
    while now <= end:
        while i < len(arrivals) and arrivals[i]["available_at"] <= now:
            s = arrivals[i]
            i += 1
            history.mark_active(hour_index(s["available_at"]))
            if s.get("category") in ("opportunity", "threat") and s.get("topic_cluster"):
                recent.append(s)
                if not s.get("duplicate_of"):
                    history.add(s["topic_cluster"], hour_index(s["event_time"]))
        # Late arrivals can be out of order by event time; evaluate_snapshot filters again.
        while recent and recent[0]["available_at"] <= now - lookback:
            recent.popleft()

        if recent:

            def mpi_baseline(topic: str) -> float:
                rows = window_counts[topic]
                while rows and rows[0][0] < now - timedelta(days=7):
                    rows.popleft()
                if len(rows) < _MIN_ROWS_FOR_BASELINE:
                    return _FALLBACK_BASELINE
                return sum(n for _, n in rows) / len(rows)

            results = evaluate_snapshot(
                list(recent),
                history.window(*baseline_period(now, config)),
                now,
                config,
                mpi_baseline,
                window_minutes=window_minutes,
                threshold=threshold,
            )
            for r in results:
                topic = r["topic_cluster"]
                window_counts[topic].append((now, r["signal_count"]))
                for name, fired in (("mpi", r["mpi_alert"]), ("cusum", r["surge"]["alert"])):
                    if not fired:
                        continue
                    previous = last_alert.get((name, topic))
                    if previous is None or now - previous > _EPISODE_GAP:
                        alerts[name].append(Alert(topic, now))
                    last_alert[(name, topic)] = now
        now += _STEP
    return alerts


def score(alerts: list[Alert], reference: dict[str, datetime], days: float) -> dict:
    """Compare alerts with the moment each topic was widely noticed.

    Topics missing from the reference are not judged. A topic whose reference is None
    was checked and never became news, so its alerts are false.
    """
    judged = [a for a in alerts if a.topic in reference]
    first: dict[str, datetime] = {}
    false = 0
    for a in sorted(judged, key=lambda a: a.at):
        noticed = reference[a.topic]
        if noticed is not None and noticed - _BEFORE <= a.at <= noticed + _AFTER:
            first.setdefault(a.topic, a.at)
        else:
            false += 1
    events = [t for t, noticed in reference.items() if noticed is not None]
    leads = [(reference[t] - at).total_seconds() / 60 for t, at in first.items()]
    return {
        "alerts": len(alerts),
        "judged": len(judged),
        "precision": (len(judged) - false) / len(judged) if judged else None,
        "recall": len(first) / len(events) if events else None,
        "false_alerts_per_day": false / days if days else None,
        "median_lead_minutes": statistics.median(leads) if leads else None,
        "detected_before_news": sum(v > 0 for v in leads) / len(leads) if leads else None,
    }


def shortfalls(days: float, events: int) -> list[str]:
    """Reasons the data cannot support a verdict yet."""
    out = []
    if days < MIN_DAYS:
        out.append(f"{days:.1f} days of signals (minimum {MIN_DAYS})")
    if events < MIN_EVENTS:
        out.append(f"{events} topics that became news (minimum {MIN_EVENTS})")
    return out


def notice_time(points: list[tuple[datetime, float]]) -> datetime | None:
    """First moment coverage reaches half of its peak, or None without a clear rise."""
    if not points:
        return None
    values = [v for _, v in points]
    typical, peak = statistics.median(values), max(values)
    if peak <= 0 or peak < 3 * typical:
        return None
    half = typical + (peak - typical) / 2
    return next(t for t, v in points if v >= half)


def load_signals(dsn: str, include_unattributed: bool = False) -> list[dict]:
    """Load classified signals. Rows without a model name are demo or legacy data."""
    where = "" if include_unattributed else "AND classifier_model IS NOT NULL"
    conn = psycopg2.connect(dsn)
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(
                f"""
                SELECT event_id::text, source, author, category, sentiment, sentiment_target,
                       urgency, intent_stage, confidence::float, calibrated_confidence::float,
                       {CLUSTER_SQL} AS topic_cluster, duplicate_of::text,
                       {EVENT_TIME_SQL} AS event_time,
                       GREATEST(enriched_at, collected_at) AS available_at
                FROM enriched_signals
                WHERE classification_status = 'ok' {where}
                ORDER BY available_at, event_id
                """
            )
            return [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()


def fetch_reference(topics: list[str], days: float) -> dict[str, datetime | None]:
    """Ask GDELT when each topic became news. Topics it cannot answer are left out."""
    span = f"{min(90, max(1, math.ceil(days) + 2))}d"
    out: dict[str, datetime | None] = {}
    for n, topic in enumerate(topics):
        if n:
            time.sleep(5.5)
        points = fetch_timeline(topic.replace("-", " "), timespan=span)
        if points is not None:
            parsed = [
                (datetime.strptime(d, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc), v)
                for d, v in points
            ]
            out[topic] = notice_time(parsed)
    return out


def _cell(value: float | None, style: str) -> str:
    return "unknown" if value is None else format(value, style)


def report(signals: list[dict], reference: dict[str, datetime | None]) -> str:
    config = load_config()
    if not signals:
        return "No classified signals stored yet. Nothing to replay."
    span = signals[-1]["available_at"] - signals[0]["available_at"]
    days = span.total_seconds() / 86400
    events = sum(v is not None for v in reference.values())
    alerts = replay(signals, config, mpi_threshold())
    lines = [
        f"Signals: {len(signals)}  Period: {days:.1f} days  Topics with reference: "
        f"{len(reference)} ({events} became news)",
        "",
        "| Detector | Alerts | Judged | Precision | Recall | False/day | Median lead | Before news |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for name in DETECTORS:
        s = score(alerts[name], reference, days)
        lines.append(
            f"| {name} | {s['alerts']} | {s['judged']} | {_cell(s['precision'], '.0%')} "
            f"| {_cell(s['recall'], '.0%')} | {_cell(s['false_alerts_per_day'], '.2f')} "
            f"| {_cell(s['median_lead_minutes'], '.0f')} min "
            f"| {_cell(s['detected_before_news'], '.0%')} |"
        )
    missing = shortfalls(days, events)
    lines += ["", "NO VERDICT, not enough data: " + "; ".join(missing) if missing else ""]
    if not missing:
        lines.append("Enough data for a comparison. Prefer the detector with fewer false alerts")
        lines.append("per day at equal or better recall and lead time.")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--reference", type=Path, default=Path("evaluation/data/reference.json"))
    parser.add_argument("--fetch-reference", action="store_true")
    parser.add_argument("--include-unattributed", action="store_true", help="demo and legacy rows")
    args = parser.parse_args()

    dsn = os.environ.get("POSTGRES_DSN", "postgresql://trend:trend@localhost:5432/trend_arbitrage")
    signals = load_signals(dsn, args.include_unattributed)
    reference: dict[str, datetime | None] = {}
    if args.reference.exists():
        stored = json.loads(args.reference.read_text(encoding="utf-8"))
        reference = {t: datetime.fromisoformat(v) if v else None for t, v in stored.items()}
    if args.fetch_reference and signals:
        # Every topic with enough signals, alerted or not, so missed events are counted.
        counts: dict[str, int] = defaultdict(int)
        for s in signals:
            if s["topic_cluster"]:
                counts[s["topic_cluster"]] += 1
        topics = sorted(t for t, n in counts.items() if n >= 3 and t not in reference)
        days = (signals[-1]["available_at"] - signals[0]["available_at"]).total_seconds() / 86400
        print(f"Looking up {len(topics)} topics (about {len(topics) * 6 / 60:.0f} min)")
        reference |= fetch_reference(topics, days)
        args.reference.write_text(
            json.dumps(
                {t: v.isoformat() if v else None for t, v in sorted(reference.items())}, indent=2
            ),
            encoding="utf-8",
        )
    print(report(signals, reference))


if __name__ == "__main__":
    main()
