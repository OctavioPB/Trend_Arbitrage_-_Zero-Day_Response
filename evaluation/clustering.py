"""Compare grouping by tags with grouping by meaning, on posts with known topics.

    python -m evaluation.clustering

Tags come from the configured classifier and vectors from the local embedding model.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from collections.abc import Sequence
from itertools import combinations
from pathlib import Path

from etl.llm import get_provider
from etl.llm.ollama_provider import OllamaProvider
from etl.tagging import normalize_tags, primary_topic
from etl.tasks.topic_assigner import assign_to_clusters, embedding_text


def pair_scores(truth: Sequence[str], groups: Sequence[str]) -> tuple[float, float]:
    """Precision and recall over all pairs, where a positive pair shares a group."""
    both = grouped = same = 0
    for i, j in combinations(range(len(truth)), 2):
        together, related = groups[i] == groups[j], truth[i] == truth[j]
        both += together and related
        grouped += together
        same += related
    return (both / grouped if grouped else 1.0), (both / same if same else 0.0)


async def _tag_and_embed(texts: list[str]) -> tuple[list[dict], list[list[float]]]:
    async with get_provider() as provider:
        gate = asyncio.Semaphore(provider.max_parallel)

        async def tag(text: str) -> dict:
            async with gate:
                result = await provider.classify(text)
            return {"raw_text": text, "topic_tags": normalize_tags(result.topic_tags)}

        signals = list(await asyncio.gather(*(tag(t) for t in texts)))
    async with OllamaProvider() as embedder:
        return signals, await embedder.embed([embedding_text(s) for s in signals])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=Path("evaluation/data/topic_posts.json"))
    args = parser.parse_args()
    data = json.loads(args.data.read_text(encoding="utf-8"))
    topics = {k: v for k, v in data.items() if not k.startswith("_")}
    # Interleave topics: clusters are built in arrival order.
    rows = sorted(
        ((n, topic, text) for topic, posts in topics.items() for n, text in enumerate(posts)),
        key=lambda r: (r[0], r[1]),
    )
    truth = [topic for _, topic, _ in rows]
    signals, vectors = asyncio.run(_tag_and_embed([text for *_, text in rows]))

    print(f"{len(rows)} posts, {len(topics)} topics\n")
    print("| Method | Precision | Recall | Groups |\n|---|---|---|---|")
    by_tag = [primary_topic(s) for s in signals]
    precision, recall = pair_scores(truth, by_tag)
    print(f"| First tag | {precision:.0%} | {recall:.0%} | {len(set(by_tag))} |")
    for step in range(50, 82, 2):
        copies = [dict(s) for s in signals]
        assign_to_clusters(copies, vectors, [], step / 100)
        groups = [s["topic_cluster"] for s in copies]
        precision, recall = pair_scores(truth, groups)
        print(
            f"| Meaning, {step / 100:.2f} | {precision:.0%} | {recall:.0%} | {len(set(groups))} |"
        )


if __name__ == "__main__":
    main()
