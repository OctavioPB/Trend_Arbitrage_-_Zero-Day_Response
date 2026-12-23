"""What a cluster's signals say: direction, independence and signs of manipulation."""

from __future__ import annotations

from collections import Counter

_URGENCY_ORDER = ("high", "medium", "low")
_URGENCY_SHARE = 1 / 3
_COORDINATED_AUTHORS = 5
_DOMINANT_AUTHOR_SHARE = 0.5
_ANONYMOUS = {"", "[deleted]", "none", "unknown"}


def direction_score(signals: list[dict]) -> float:
    """Confidence-weighted balance: +1 all opportunity, -1 all threat."""
    total = balance = 0.0
    for s in signals:
        sign = {"opportunity": 1, "threat": -1}.get(s.get("category") or "", 0)
        weight = float(s.get("calibrated_confidence") or s.get("confidence") or 0.0)
        if sign:
            total += weight
            balance += sign * weight
    return round(balance / total, 3) if total else 0.0


def summarize(signals: list[dict]) -> dict:
    """Describe a cluster window.

    Args:
        signals: All signals in the window, copies included (duplicate_of set).

    Returns:
        JSON-serializable evidence, stored with decisions and Golden Records.
    """
    originals = [s for s in signals if not s.get("duplicate_of")]
    authors = Counter(a for a in map(_author, originals) if a)
    copies = Counter(s["duplicate_of"] for s in signals if s.get("duplicate_of"))
    reasons: list[str] = []

    if copies:
        original, count = copies.most_common(1)[0]
        posters = {
            a
            for s in signals
            if s.get("duplicate_of") == original or s.get("event_id") == original
            for a in [_author(s)]
            if a
        }
        # Syndicated news is normal. Many people posting the same words is not.
        social = any(
            s.get("source") in ("twitter", "reddit", "linkedin")
            for s in signals
            if s.get("duplicate_of") == original
        )
        if social and len(posters) >= _COORDINATED_AUTHORS:
            reasons.append(f"{len(posters)} accounts posted near-identical text")
        spread = count + 1
    else:
        spread = 1

    if len(originals) >= 4 and authors:
        name, count = authors.most_common(1)[0]
        if count / len(originals) > _DOMINANT_AUTHOR_SHARE:
            reasons.append(f"one author wrote {count} of {len(originals)} posts")

    return {
        "signals": len(originals),
        "copies": len(signals) - len(originals),
        "largest_spread": spread,
        "opportunity": sum(s.get("category") == "opportunity" for s in originals),
        "threat": sum(s.get("category") == "threat" for s in originals),
        "direction": direction_score(originals),
        "urgency": _urgency(originals),
        "independent_authors": len(authors),
        "sources": sorted({s["source"] for s in originals if s.get("source")}),
        "ready_to_switch": sum(s.get("intent_stage") == "ready_to_switch" for s in originals),
        "needs_review": bool(reasons),
        "review_reasons": reasons,
    }


def _author(signal: dict) -> str:
    author = str(signal.get("author") or "").strip().lower()
    return "" if author in _ANONYMOUS else f"{signal.get('source')}:{author}"


def _urgency(signals: list[dict]) -> str:
    """Highest level reached by at least a third of the signals."""
    counts = Counter(s.get("urgency") for s in signals)
    running = 0
    for level in _URGENCY_ORDER:
        running += counts[level]
        if signals and running / len(signals) >= _URGENCY_SHARE:
            return level
    return "low"
