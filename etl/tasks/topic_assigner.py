"""Assign each signal to a topic cluster.

CLUSTERING_MODE=tags      group by the first normalized tag (default)
CLUSTERING_MODE=semantic  group by meaning, using local embeddings

If embeddings are unavailable, semantic mode falls back to tags, so clustering can
never stop signals from being stored.
"""

from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import dataclass

import numpy as np

from etl.llm.base import LLMUnavailableError
from etl.llm.ollama_provider import OllamaProvider
from etl.tagging import UNTAGGED, primary_topic

logger = logging.getLogger(__name__)

ACTIVE_DAYS = 7
_MAX_WEIGHT = 50  # caps how slowly a large cluster's center can move
_EMBED_BATCH = 32


@dataclass
class Cluster:
    key: str
    centroid: np.ndarray
    count: int
    display_name: str
    changed: bool = False


def similarity_threshold() -> float:
    return float(os.environ.get("CLUSTER_SIMILARITY", "0.66"))


def embedding_text(signal: dict) -> str:
    """Text to embed. Tags alone are too short to separate topics reliably."""
    tags = ", ".join(t.replace("-", " ") for t in signal.get("topic_tags") or [])
    return f"Topic: {tags}\n{(signal.get('raw_text') or '')[:1000]}"


def assign_to_clusters(
    signals: list[dict], vectors: list[list[float]], clusters: list[Cluster], threshold: float
) -> list[Cluster]:
    """Join each signal to the nearest cluster or open a new one. Returns all clusters."""
    clusters = list(clusters)
    keys = {c.key for c in clusters}
    for signal, raw in zip(signals, vectors):
        vector = _unit(np.asarray(raw, dtype=np.float32))
        best, score = None, -1.0
        if clusters:
            scores = np.stack([c.centroid for c in clusters]) @ vector
            best = clusters[int(scores.argmax())]
            score = float(scores.max())
        if best is not None and score >= threshold:
            weight = min(best.count, _MAX_WEIGHT)
            best.centroid = _unit(best.centroid * weight + vector)
            best.count += 1
            best.changed = True
        else:
            base = primary_topic({"topic_tags": signal.get("topic_tags")})
            key, n = base, 2
            while key in keys:
                key, n = f"{base}-{n}", n + 1
            keys.add(key)
            best = Cluster(key, vector, 1, base.replace("-", " "), changed=True)
            clusters.append(best)
        signal["topic_cluster"] = best.key
    return clusters


def assign_topics(conn, signals: list[dict]) -> None:
    """Set topic_cluster on every classified signal, in place. The caller commits."""
    for signal in signals:
        signal["topic_cluster"] = None
    # Noise is never grouped: it would create clusters nobody monitors.
    active = [
        s for s in signals if s.get("category") in ("opportunity", "threat") and s["topic_tags"]
    ]
    for signal in active:
        signal["topic_cluster"] = primary_topic({"topic_tags": signal["topic_tags"]})
    if not active or os.environ.get("CLUSTERING_MODE", "tags").lower() != "semantic":
        return

    try:
        model, vectors = asyncio.run(_embed([embedding_text(s) for s in active]))
    except (LLMUnavailableError, KeyError) as exc:
        logger.error("Embeddings unavailable, grouping by tag instead: %s", exc)
        return

    with conn.cursor() as cur:
        # One writer at a time, so two batches cannot open the same cluster twice.
        cur.execute("SELECT pg_advisory_xact_lock(hashtext('topic_clusters'))")
        cur.execute(
            """
            SELECT key, centroid, signal_count, display_name FROM topic_clusters
            WHERE embedding_model = %s AND merged_into IS NULL
              AND last_seen >= NOW() - (%s * INTERVAL '1 day')
            """,
            (model, ACTIVE_DAYS),
        )
        known = [Cluster(k, np.asarray(c, np.float32), n, d) for k, c, n, d in cur.fetchall()]
        cur.execute("SELECT key FROM topic_clusters")
        taken = {row[0] for row in cur.fetchall()} - {c.key for c in known}

        for cluster in assign_to_clusters(active, vectors, known, similarity_threshold()):
            if not cluster.changed:
                continue
            if cluster.key in taken:  # an old cluster with this name has gone quiet: revive it
                logger.info("Reviving inactive topic cluster %r", cluster.key)
            cur.execute(
                """
                INSERT INTO topic_clusters
                    (key, display_name, embedding_model, centroid, signal_count)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (key) DO UPDATE SET
                    centroid = EXCLUDED.centroid,
                    embedding_model = EXCLUDED.embedding_model,
                    signal_count = EXCLUDED.signal_count,
                    merged_into = NULL,
                    last_seen = NOW()
                """,
                (
                    cluster.key,
                    cluster.display_name,
                    model,
                    [float(x) for x in cluster.centroid],
                    cluster.count,
                ),
            )


async def _embed(texts: list[str]) -> tuple[str, list[list[float]]]:
    async with OllamaProvider() as provider:
        out: list[list[float]] = []
        for i in range(0, len(texts), _EMBED_BATCH):
            out += await provider.embed(texts[i : i + _EMBED_BATCH])
        return provider.embedding_model, out


def _unit(vector: np.ndarray) -> np.ndarray:
    norm = float(np.linalg.norm(vector))
    return vector / norm if norm else vector


__all__ = ["UNTAGGED", "Cluster", "assign_to_clusters", "assign_topics", "embedding_text"]
