"""Near-duplicate detection with MinHash.

A press release copied to 30 sites is one piece of evidence with a spread of 30,
not 30 independent signals. Copies are stored with duplicate_of set and are left
out of surge counts.
"""

from __future__ import annotations

import hashlib
import re

import numpy as np

NUM_HASHES = 64
SIMILARITY_THRESHOLD = 0.8
MIN_WORDS = 8  # shorter texts repeat by chance ("same here")
LOOKBACK_HOURS = 48
_SHINGLE = 3
_PRIME = (1 << 61) - 1
_WORD = re.compile(r"\w+", re.UNICODE)
_URL = re.compile(r"https?://\S+")

_rng = np.random.default_rng(20261222)
_A = [int(x) for x in _rng.integers(1, _PRIME, NUM_HASHES)]
_B = [int(x) for x in _rng.integers(0, _PRIME, NUM_HASHES)]


def minhash(text: str) -> list[int] | None:
    """Return a MinHash signature, or None when the text is too short to compare."""
    words = _WORD.findall(_URL.sub(" ", text).lower())
    if len(words) < MIN_WORDS:
        return None
    shingles = {" ".join(words[i : i + _SHINGLE]) for i in range(len(words) - _SHINGLE + 1)}
    base = [
        int.from_bytes(hashlib.blake2b(s.encode(), digest_size=7).digest(), "big") for s in shingles
    ]
    return [min((a * h + b) % _PRIME for h in base) for a, b in zip(_A, _B)]


def similarity(a: list[int], b: list[int]) -> float:
    """Estimate Jaccard similarity from two signatures."""
    return float(np.mean(np.asarray(a) == np.asarray(b)))


def mark_duplicates(signals: list[dict], recent: list[tuple[str, list[int]]]) -> None:
    """Set minhash and duplicate_of on each signal, in place.

    Args:
        signals: New signals, oldest first.
        recent:  (event_id, signature) of stored originals to compare against.
    """
    ids = [event_id for event_id, _ in recent]
    matrix = [sig for _, sig in recent]
    for signal in signals:
        signature = minhash(signal.get("raw_text") or "")
        signal["minhash"] = signature
        signal["duplicate_of"] = None
        if signature is None:
            continue
        if matrix:
            scores = np.mean(np.asarray(matrix) == np.asarray(signature), axis=1)
            best = int(scores.argmax())
            if scores[best] >= SIMILARITY_THRESHOLD and ids[best] != signal["event_id"]:
                signal["duplicate_of"] = ids[best]
                continue
        ids.append(signal["event_id"])
        matrix.append(signature)


def load_recent_signatures(conn, hours: int = LOOKBACK_HOURS) -> list[tuple[str, list[int]]]:
    """Load signatures of stored originals from the last few hours."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT event_id::text, minhash FROM enriched_signals
            WHERE minhash IS NOT NULL AND duplicate_of IS NULL
              AND collected_at >= NOW() - (%s * INTERVAL '1 hour')
            ORDER BY collected_at DESC
            LIMIT 20000
            """,
            (hours,),
        )
        return [(row[0], row[1]) for row in cur.fetchall()]
