# Pipeline reference

> Technical reference for [Trend Arbitrage & Zero-Day Response](../README.md).

## Architecture

```
Data Sources
  Reddit · Twitter/X · LinkedIn · News APIs · RSS · Competitor scrapers
        │
        ▼
  Kafka (raw_signals)          ← ingestion safety valve; absorbs burst traffic
        │
        ├─── Batch path (ENRICHMENT_MODE=batch) ──────────────────────────────┐
        │    Airflow DAG (5-min schedule)                                      │
        │    LLM classification → enriched_signals table                      │
        │                                                                      │
        └─── Streaming path (ENRICHMENT_MODE=streaming) ─────────────────────┤
             ClassifierStream  → enriched_signals topic + DB (< 30 s)         │
             MPIStream         → mpi_update topic (in-memory rolling window)  │
             GoldenRecordStream→ golden_record_ready topic                     │
                                                                               ▼
                                                             Predictive Engine
                                                               MPI (0–1 per cluster)
                                                               Golden Records
                                                                      │
                                                                      ▼
                                                         FastAPI + WebSocket
                                                         React Heat Map Dashboard
                                                         Ad Platform Sync (Google / Meta)
                                                         Performance Feedback Loop
```

## Pipeline Layers

### Layer 1 — Ingestion (Kafka)

Six producers publish raw events to the `raw_signals` Kafka topic:

| Producer | Source | Notes |
|---|---|---|
| `reddit_producer.py` | Reddit API (praw) | Polls subreddits every 90 s |
| `twitter_producer.py` | Twitter v2 filtered stream | Tracks competitor handles + brand terms |
| `linkedin_producer.py` | LinkedIn via RapidAPI | Company posts every 10 min |
| `news_producer.py` | NewsAPI + GDELT | Keyword search every 5 min |
| `rss_producer.py` | RSS/Atom feeds | Configurable feed list in `config/rss_feeds.json` |
| `scraper_producer.py` | Playwright headless | Respects robots.txt; randomised delays 3–8 s |

Raw event schema:
```json
{
  "event_id": "uuid4",
  "source": "reddit | twitter | linkedin | news | rss | scraper",
  "collected_at": "ISO8601",
  "raw_text": "...",
  "url": "...",
  "author": "...",
  "engagement_score": 0.0,
  "metadata": {}
}
```

### Layer 2 — Semantic ETL (Airflow + LLM)

Airflow DAG `semantic_enrichment_dag` (5-min schedule) or `ClassifierStream` (streaming mode) classifies raw signals with a local Qwen model (or Claude, with `LLM_PROVIDER=anthropic`):

```json
{
  "category": "opportunity | threat | noise",
  "confidence": 0.87,
  "topic_tags": ["ai-chips", "gpu-shortage"],
  "sentiment": "positive | negative | neutral",
  "urgency": "low | medium | high",
  "sentiment_target": "own_brand | competitor | category | none",
  "intent_stage": "none | complaining | comparing | ready_to_switch",
  "reasoning": "one-sentence explanation"
}
```

- Processes signals in async micro-batches; exponential backoff on 429 errors
- Responses with `confidence < 0.6` are stored for human review, not discarded
- If classification fails, the signal is stored as `classification_status="failed"` with no category and is retried later. It is never recorded as noise
- Near-identical copies keep their row but point at the first one (`duplicate_of`) and count once
- `CLUSTERING_MODE=tags` groups by first tag; `semantic` groups by meaning with local embeddings
- Post text is treated as data. The prompts say so, and spending rules are enforced in code, not by the model

### Layer 3 — Predictive Processing

**Market Pressure Index (MPI):**

```
MPI = (volume_score × 0.40) + (velocity_score × 0.35) + (sentiment_score × 0.25)

volume_score    = Σ source_weight[s] / baseline_avg_signals   [0–1]
velocity_score  = (signals_last_15min / signals_prev_15min) - 1 [0–1]
sentiment_score = proportion of positive signals in window      [0–1]
```

**Surge detector (CUSUM):** compares 5-minute counts with each topic's own normal level, including quiet hours and the time of day, and accumulates evidence of an increase. Settings: `config/detector.json`.

Both run on every evaluation, from the same code in batch and streaming (`predictive/detection.py`). `DETECTOR=mpi` (default, `MPI ≥ MPI_THRESHOLD`) or `DETECTOR=cusum` selects which one may raise alerts. The other is only logged to `detector_decisions`.

On an alert, Gemma checks the cluster and a **Golden Record** is stored with evidence, an audience brief, a recommended action and a TTL:

| `verification_status` | Meaning | Automatic actions |
|---|---|---|
| `verified` | The posts support it | Allowed, subject to the rules below |
| `unverified` | The verifier was unavailable or cited nothing | Bid changes blocked |
| `rejected` | Not actionable, or manipulated | None |

Bid changes also need: mostly opportunity signals, enough independent authors, more than one source, and no sign of coordination (`playbooks/guards.py`). `PLAYBOOKS_DRY_RUN=true` by default.

**Arbitrage Gap** = surge probability × relevance × (1 − saturation). Saturation is GDELT news volume; relevance needs a description in `config/company_profile.json`. Unknown parts are shown as unknown. It is guidance only and triggers nothing.

### Layer 4 — Visualization & Integrations

- **React dashboard** — heat map (X = cluster, Y = 5-min time bucket, colour = the MPI that detection uses, gray when a topic has fewer than 3 signals in the window); WebSocket push every 60 s; plus the Arbitrage Gap chart and a Review page for labeling signals
- **Ad platform sync** — Google Ads custom audiences + Meta custom audiences created automatically on Golden Record trigger (F5)
- **Automated playbooks** — configurable action chains (bid adjustment, content brief webhook, Slack alert) per topic cluster (F6)
- **Performance feedback loop** — CTR/conversions collected 24 h after audience sync; calibration proposals generated weekly; human-approved threshold and weight updates (F7)

## Operating Modes

### Batch mode (default)

Airflow DAG runs every 5 minutes, polls Kafka, classifies signals in batches of 20, writes to DB. Latency: 1–10 minutes from ingestion to Golden Record.

```bash
ENRICHMENT_MODE=batch   # default — no streaming containers needed
```

### Streaming mode

Three long-running services replace the Airflow ETL hot path. Latency: < 30 seconds end-to-end.

```bash
ENRICHMENT_MODE=streaming
docker-compose --profile streaming up -d
```

The Airflow DAGs remain deployed and functional as a fallback. Switching back to batch mode is `ENRICHMENT_MODE=batch` + stopping the streaming containers — no schema changes.

**Exactly-once semantics in streaming mode:**

- `enable_auto_commit=False` — Kafka offsets committed manually after DB write succeeds
- `kafka_stream_offsets` table stores committed position per (consumer_group, topic, partition)
- On restart, consumers seek to the stored offset and resume without reprocessing
- `enriched_signals` inserts only ever replace a failed classification — safe to replay
- If the database is down, the consumer seeks back and reads the batch again

## Measuring quality

| Command | Answers |
|---|---|
| `python -m evaluation.synthetic` | How each detector behaves on traffic with a known truth |
| `python -m evaluation.replay --fetch-reference` | Precision, recall, lead time and false alerts on stored signals (sends topic names to GDELT) |
| `python -m evaluation.classifier_eval --calibrate` | Classifier accuracy against human labels; fits confidence |
| `python -m evaluation.clustering` | Grouping by tags compared with grouping by meaning |

Replay gives no verdict below 14 days and 20 topics that became news. The classifier report needs 100 labels.
