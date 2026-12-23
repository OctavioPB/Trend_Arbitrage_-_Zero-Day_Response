"""Hard limits on spending. Ordinary code, so no model output can bypass them.

A missing field blocks: a Golden Record must prove it is safe to act on.
"""

from __future__ import annotations

SPENDING_ACTIONS = {"bid_adjustment"}
MIN_INDEPENDENT_AUTHORS = 3
MIN_SOURCES = 2


def spend_block_reason(golden_record: dict, action: dict) -> str | None:
    """Return why a spending action must not run, or None when it may.

    An action can set "guard": {"min_independent_authors": N, "min_sources": N}.
    """
    evidence = golden_record.get("evidence") or {}
    guard = action.get("guard") or {}
    min_authors = int(guard.get("min_independent_authors", MIN_INDEPENDENT_AUTHORS))
    min_sources = int(guard.get("min_sources", MIN_SOURCES))

    if not evidence:
        return "no evidence attached to the Golden Record"
    verdict = (evidence.get("verification") or {}).get("verdict")
    if verdict == "threat" or float(evidence.get("direction") or 0.0) <= 0:
        return "the cluster is not opportunity-led"
    if golden_record.get("verification_status") != "verified" or verdict != "opportunity":
        return "the cluster has not been verified as an opportunity"
    if evidence.get("needs_review"):
        return "the cluster is waiting for human review"
    authors = int(evidence.get("independent_authors") or 0)
    if authors < min_authors:
        return f"only {authors} independent author(s), {min_authors} required"
    sources = len(evidence.get("sources") or [])
    if sources < min_sources:
        return f"only {sources} source(s), {min_sources} required"
    return None
