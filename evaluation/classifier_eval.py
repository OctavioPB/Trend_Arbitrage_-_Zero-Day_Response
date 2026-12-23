"""Measure classifiers against labels made by people (table signal_labels).

    python -m evaluation.classifier_eval                                # configured model
    python -m evaluation.classifier_eval --models MODEL_A MODEL_B       # compare
    python -m evaluation.classifier_eval --calibrate                    # and fit confidence

Signals are classified again with the current prompt, so the result always describes the
prompt in use. Models run one after another because two do not fit on the GPU.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os

import numpy as np
import psycopg2
import psycopg2.extras

from etl.calibration import (
    apply_calibration,
    calibration_error,
    calibration_path,
    fit_isotonic,
    prompt_fingerprint,
    review_cutoff,
)
from etl.llm import get_provider
from etl.llm.base import LLMUnavailableError

CATEGORIES = ("opportunity", "threat", "noise")
MIN_LABELS = 100
MAX_UNREVIEWED_ERROR = 0.05


def load_labels(dsn: str) -> list[dict]:
    """Newest label per signal. in_sample marks the random share, free of queue bias."""
    conn = psycopg2.connect(dsn)
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(
                """
                SELECT DISTINCT ON (l.event_id) l.event_id::text, l.category, l.blind,
                       l.suggested_category, e.raw_text,
                       ('x' || substr(md5(l.event_id::text), 1, 6))::bit(24)::int % 20 = 0
                           AS in_sample
                FROM signal_labels l JOIN enriched_signals e USING (event_id)
                WHERE COALESCE(e.raw_text, '') <> ''
                ORDER BY l.event_id, l.created_at DESC
                """
            )
            return [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()


async def predict(texts: list[str], model: str | None = None) -> tuple[str, list]:
    """Classify texts. Returns the model name and one (category, confidence) or None each."""
    async with get_provider() as provider:
        if model:
            provider.classifier_model = model
        gate = asyncio.Semaphore(provider.max_parallel)

        async def one(text: str) -> tuple[str, float] | None:
            async with gate:
                try:
                    result = await provider.classify(text)
                except LLMUnavailableError:
                    raise
                except ValueError:  # unusable answer: counted as wrong
                    return None
                return result.category, result.confidence

        return provider.classifier_model, await asyncio.gather(*(one(t) for t in texts))


def metrics(truth: list[str], predictions: list) -> dict:
    """Accuracy, precision and recall per category, and calibration error."""
    guess = [p[0] if p else None for p in predictions]
    out: dict = {
        "n": len(truth),
        "failed": guess.count(None),
        "accuracy": sum(g == t for g, t in zip(guess, truth)) / len(truth),
    }
    for c in CATEGORIES:
        hits = sum(g == t == c for g, t in zip(guess, truth))
        out[f"{c}_recall"] = hits / truth.count(c) if c in truth else None
        out[f"{c}_precision"] = hits / guess.count(c) if c in guess else None
    answered = [(p[1], p[0] == t) for p, t in zip(predictions, truth) if p]
    if answered:
        confidence, correct = map(np.array, zip(*answered))
        out["calibration_error"] = calibration_error(confidence, correct.astype(float))
    return out


def fit_calibration(labels: list[dict], predictions: list, model: str) -> tuple[dict | None, str]:
    """Fit on 60% of labels and keep the result only if it helps on the other 40%."""
    rows = [
        (p[1], float(p[0] == lab["category"]), lab["in_sample"], lab["event_id"])
        for p, lab in zip(predictions, labels)
        if p
    ]
    if len(rows) < MIN_LABELS:
        return None, f"Not calibrated: {len(rows)} usable labels, minimum {MIN_LABELS}."
    rows.sort(key=lambda r: r[3])  # ids are random, so this is a repeatable shuffle
    confidence, correct = np.array([r[0] for r in rows]), np.array([r[1] for r in rows])
    if len(np.unique(confidence)) < 3:
        return None, "Not calibrated: the model gives almost the same confidence every time."
    cut = int(len(rows) * 0.6)
    x, y = fit_isotonic(confidence[:cut], correct[:cut])
    curve = {"x": x, "y": y}
    adjusted = np.array([apply_calibration(c, curve) for c in confidence[cut:]])
    before = calibration_error(confidence[cut:], correct[cut:])
    after = calibration_error(adjusted, correct[cut:])
    if after >= before:
        return None, f"Not calibrated: error on held-out labels did not fall ({before:.3f})."

    sample = np.array([r[2] for r in rows])
    cutoff = None
    if sample.sum() >= MIN_LABELS:
        cutoff = review_cutoff(confidence[sample], correct[sample], MAX_UNREVIEWED_ERROR)
    return (
        {
            "model": model,
            "prompt": prompt_fingerprint(),
            "labels": len(rows),
            "error_before": round(before, 4),
            "error_after": round(after, 4),
            "review_below": cutoff,
            **curve,
        },
        f"Calibration error on held-out labels: {before:.3f} -> {after:.3f}",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--models", nargs="*", default=[None])
    parser.add_argument("--calibrate", action="store_true", help="fit and save the first model")
    args = parser.parse_args()
    dsn = os.environ.get("POSTGRES_DSN", "postgresql://trend:trend@localhost:5432/trend_arbitrage")
    labels = load_labels(dsn)
    if not labels:
        print("No labels yet. Label signals on the Review page of the dashboard first.")
        return
    truth = [lab["category"] for lab in labels]

    for blind in (True, False):
        group = [lab for lab in labels if lab["blind"] is blind and lab["suggested_category"]]
        if group:
            agree = sum(g["category"] == g["suggested_category"] for g in group) / len(group)
            shown = "hidden" if blind else "shown"
            print(f"People agreed with the model on {agree:.0%} of {len(group)} (answer {shown})")

    for i, model in enumerate(args.models or [None]):
        name, predictions = asyncio.run(predict([lab["raw_text"] for lab in labels], model))
        print(f"\n## {name}")
        for key, value in metrics(truth, predictions).items():
            print(
                f"  {key:22} {value if value is None or isinstance(value, int) else f'{value:.3f}'}"
            )
        if args.calibrate and i == 0:
            fitted, message = fit_calibration(labels, predictions, name)
            print(" ", message)
            if fitted:
                calibration_path().write_text(json.dumps(fitted, indent=2), encoding="utf-8")
                print("  Saved to", calibration_path())
    if len(labels) < MIN_LABELS:
        print(f"\nNO VERDICT: {len(labels)} labels, minimum {MIN_LABELS} (target 300).")


if __name__ == "__main__":
    main()
