"""Shared topic-tag normalization.

Every place that stores, groups or matches topic tags must use normalize_tag so
that "Electric Vehicles", "electric vehicles" and "electric-vehicles" are one
topic, and playbook patterns such as "competitor-*" can match classifier output.
"""

from __future__ import annotations

import re
import unicodedata

UNTAGGED = "__untagged__"
_SEPARATORS = re.compile(r"[\s_\-/]+")


def normalize_tag(tag: str) -> str:
    """Lowercase a tag and join its words with hyphens. Accents are kept."""
    text = unicodedata.normalize("NFC", str(tag)).lower().strip().strip("#\"'.,;:")
    return _SEPARATORS.sub("-", text).strip("-")


def normalize_tags(tags: list[str] | None) -> list[str]:
    """Normalize tags, dropping blanks and repeats while preserving order."""
    return list(dict.fromkeys(t for t in (normalize_tag(x) for x in tags or []) if t))


def primary_topic(signal: dict) -> str:
    """Return the cluster key of a signal: its assigned cluster, else its first tag."""
    if signal.get("topic_cluster"):
        return str(signal["topic_cluster"])
    tags = normalize_tags(signal.get("topic_tags"))
    return tags[0] if tags else UNTAGGED
