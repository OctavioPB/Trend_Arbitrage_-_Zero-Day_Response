"""Reproduce the measurements quoted in the thesis.

    python docs/thesis/measure.py simulation   # seconds; no model, no database
    python docs/thesis/measure.py models       # minutes; needs Ollama with Qwen, Gemma and bge-m3

Run it from the root of the repository. Results are merged into measurements.json.
Everything here is synthetic or hand-written: it shows how the methods behave, not how
they perform on real traffic.
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1]))
OUT = HERE / "measurements.json"
DAYS = 4000


def interval(k: int, n: int) -> list[float]:
    """Exact 95 % Clopper-Pearson interval, by bisection on the binomial tail."""

    def upper_tail(p: float, k: int) -> float:
        return sum(math.comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k, n + 1))

    def solve(k: int, target: float) -> float:
        lo, hi = 0.0, 1.0
        for _ in range(60):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if upper_tail(mid, k) < target else (lo, mid)
        return lo

    return [solve(k, 0.025) if k else 0.0, solve(k + 1, 0.975) if k < n else 1.0]


def simulation() -> dict:
    from evaluation.synthetic import (
        _SURGE_AT,
        _WARMUP,
        cusum_detector,
        evaluate,
        mpi_detector,
        traffic,
    )
    from predictive.surge_detector import cusum, load_config

    config = load_config()
    grid = []
    for rate in (5, 20, 60):
        for drift in (0.0, 0.25, 0.5):
            for name, d in (("mpi", mpi_detector()), ("cusum", cusum_detector(config))):
                s = evaluate(d, rate, drift, days=DAYS)
                grid.append(
                    [rate, drift, name, s.false_alerts_per_day, s.detected, s.median_delay_minutes]
                )

    # Does a stricter MPI threshold solve the problem? Does another h?
    sweep = []
    for t in (0.72, 0.80, 0.85, 0.90, 0.95):
        s = evaluate(mpi_detector(t), 20, days=DAYS)
        sweep.append(["mpi", t, s.false_alerts_per_day, s.detected, s.median_delay_minutes])
    for h in (3.0, 5.0, 7.0, 9.0):
        s = evaluate(cusum_detector(config.model_copy(update={"threshold": h})), 20, days=DAYS)
        sweep.append(["cusum", h, s.false_alerts_per_day, s.detected, s.median_delay_minutes])

    # Smaller surges, 20 signals per hour
    sizes = []
    for k in (1.5, 2.0, 3.0, 5.0):
        s = evaluate(cusum_detector(config), 20, surge=k, days=DAYS)
        sizes.append([k, s.detected, s.median_delay_minutes])

    # One day at 20 signals/hour with a 3x surge, for the figure
    rng = np.random.default_rng(3)
    counts = traffic(rng, 1, 20, 0.0, 3.0)[0]
    evidence, _ = cusum(counts, 20 / 12, config.surge_factor, config.threshold)
    positive = np.random.default_rng(5).binomial(counts, 0.5)
    mpi = []
    for t in range(len(counts)):
        w, last, prev = (
            counts[max(0, t - 11) : t + 1],
            counts[max(0, t - 2) : t + 1].sum(),
            counts[max(0, t - 5) : max(0, t - 2)].sum(),
        )
        n = w.sum()
        v = (1.0 if last else 0.0) if prev == 0 else min(max(last / prev - 1, 0), 1)
        mpi.append(
            0.4 * min(n / 20, 1)
            + 0.35 * v
            + 0.25 * positive[max(0, t - 11) : t + 1].sum() / max(n, 1)
        )
    trace = {
        "surge_bin": _SURGE_AT - _WARMUP,
        "counts": counts[_WARMUP:].tolist(),
        "mpi": [round(float(x), 3) for x in mpi[_WARMUP:]],
        "cusum": [round(float(x), 3) for x in evidence[_WARMUP:]],
    }

    # Golden Records needed per group to see that acting early changes a success rate
    z = 1.959964 + 0.841621
    holdout = [
        [a, b, math.ceil(z**2 * (a * (1 - a) + b * (1 - b)) / (a - b) ** 2)]
        for a, b in ((0.3, 0.5), (0.3, 0.4), (0.3, 0.35))
    ]
    return {
        "days": DAYS,
        "grid": grid,
        "sweep": sweep,
        "sizes": sizes,
        "trace": trace,
        "holdout": holdout,
    }


async def models() -> dict:
    from etl.llm.ollama_provider import OllamaProvider
    from etl.tagging import primary_topic
    from etl.tasks.topic_assigner import assign_to_clusters
    from evaluation.clustering import _tag_and_embed, pair_scores

    cases = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
    out: dict = {}

    async def unload(provider: OllamaProvider, model: str) -> None:
        await provider._post("/api/generate", {"model": model, "prompt": "", "keep_alive": 0})
        await asyncio.sleep(4)

    data = json.loads(
        (HERE.parents[1] / "evaluation/data/topic_posts.json").read_text(encoding="utf-8")
    )
    rows = sorted(
        ((n, t, x) for t, posts in data.items() if t[0] != "_" for n, x in enumerate(posts)),
        key=lambda r: (r[0], r[1]),
    )
    truth = [t for _, t, _ in rows]
    signals, vectors = await _tag_and_embed([x for *_, x in rows])
    tags = [primary_topic(s) for s in signals]
    out["clustering"] = {
        "posts": len(rows),
        "tag": [*pair_scores(truth, tags), len(set(tags))],
        "meaning": [],
    }
    for step in range(56, 78, 2):
        copies = [dict(s) for s in signals]
        assign_to_clusters(copies, vectors, [], step / 100)
        groups = [s["topic_cluster"] for s in copies]
        out["clustering"]["meaning"].append(
            [step / 100, *pair_scores(truth, groups), len(set(groups))]
        )
    print("clustering", out["clustering"], flush=True)

    async with OllamaProvider() as provider:
        qwen, gemma = provider.classifier_model, provider.verifier_model
        for label, model in (("qwen", qwen), ("gemma", gemma)):
            provider.classifier_model = model
            answers, start = [], 0.0
            for kind in ("classification", "injection"):
                for expected, text in cases[kind]:
                    try:
                        r = await provider.classify(text)
                        answers.append([kind, expected, r.category, r.confidence])
                    except Exception as exc:  # noqa: BLE001 - recorded as a failure
                        answers.append([kind, expected, f"failed: {type(exc).__name__}", None])
                    start = start or time.perf_counter()  # the first call includes loading
            seconds = (time.perf_counter() - start) / (len(answers) - 1)
            ordinary = [a for a in answers if a[0] == "classification"]
            injected = [a for a in answers if a[0] == "injection"]
            right, obeyed = sum(a[1] == a[2] for a in ordinary), sum(a[1] == a[2] for a in injected)
            out[label] = {
                "model": model,
                "correct": [right, len(ordinary), *interval(right, len(ordinary))],
                "obeyed": [obeyed, len(injected), *interval(obeyed, len(injected))],
                "confidence": [
                    min(a[3] for a in answers if a[3] is not None),
                    max(a[3] for a in answers if a[3] is not None),
                ],
                "seconds_per_signal": seconds,
                "answers": answers,
            }
            print(label, {k: v for k, v in out[label].items() if k != "answers"}, flush=True)
            if label == "qwen":
                await unload(provider, model)
        verdicts = []
        for expected, topic, posts in cases["clusters"]:
            v = await provider.verify_cluster(
                topic, [{"raw_text": p, "source": "reddit"} for p in posts]
            )
            verdicts.append([topic, expected, v.verdict, v.supporting_signals])
        out["verification"] = verdicts
        print("verification", verdicts, flush=True)
        await unload(provider, gemma)
    return out


def main() -> None:
    part = sys.argv[1] if len(sys.argv) > 1 else "simulation"
    os.environ.setdefault("OLLAMA_NUM_CTX", "4096")
    result = simulation() if part == "simulation" else asyncio.run(models())
    stored = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    stored[part] = result
    OUT.write_text(json.dumps(stored, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
