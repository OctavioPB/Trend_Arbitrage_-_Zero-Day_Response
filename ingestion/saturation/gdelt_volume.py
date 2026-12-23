"""News coverage volume from GDELT's timeline mode.

The news producer fetches article lists, which are capped and cannot show how much
coverage exists. Timeline mode returns the share of all monitored articles that match.
"""

from __future__ import annotations

import logging
import re

import requests

logger = logging.getLogger(__name__)

_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
_TIMEOUT = 15


def fetch_timeline(topic: str, timespan: str = "24h") -> list[tuple[str, float]] | None:
    """Return (timestamp, percent of all articles) points, or None if unavailable."""
    phrase = re.sub(r"[^\w\s]", " ", topic, flags=re.UNICODE)
    phrase = " ".join(phrase.split())
    if len(phrase) < 3:
        return None
    query = f'"{phrase}"' if " " in phrase else phrase
    try:
        response = requests.get(
            _URL,
            params={
                "query": query,
                "mode": "timelinevol",
                "timespan": timespan,
                "format": "json",
            },
            timeout=_TIMEOUT,
        )
        if response.status_code != 200:
            logger.warning("GDELT timeline returned %d for %r", response.status_code, phrase)
            return None
        series = response.json().get("timeline")
    except (requests.RequestException, ValueError) as exc:
        logger.warning("GDELT timeline unavailable for %r: %s", phrase, type(exc).__name__)
        return None
    if series is None:
        return None
    # An empty list is a real answer: GDELT found no coverage.
    return [(p["date"], float(p["value"])) for p in series[0]["data"]] if series else []


def coverage_volume(topic: str) -> float | None:
    """Average share of news coverage over the last few hours, or None if unknown."""
    points = fetch_timeline(topic)
    if points is None:
        return None
    recent = [value for _, value in points[-16:]]
    return sum(recent) / len(recent) if recent else 0.0


def saturation_from_volume(volume_pct: float, half_point: float) -> float:
    """Map coverage to 0-1, reaching 0.5 at half_point."""
    return round(volume_pct / (volume_pct + half_point), 3)
