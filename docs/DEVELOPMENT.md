# Development

> Technical reference for [Trend Arbitrage & Zero-Day Response](../README.md).

## Tech Stack

| Layer | Technology |
|---|---|
| Message broker | Apache Kafka 7.5 (Confluent) + Zookeeper |
| Orchestration | Apache Airflow 2.8.4 |
| LLM classification | Local Ollama (Qwen classifies, Gemma verifies); Claude optional |
| Data store | PostgreSQL 16 + Redis 7 |
| Backend API | FastAPI + Uvicorn |
| Frontend | React + Recharts |
| Streaming | kafka-python + asyncio (ClassifierStream / MPIStream / GoldenRecordStream) |
| Containerisation | Docker Compose |
| Migrations | Alembic |
| Auth | JWT (python-jose) + OAuth2 password grant |
| Ad platforms | Google Ads API (GAQL) + Meta Graph API |

## Project Structure

```
ingestion/
  producers/          Six Kafka producers (Reddit, Twitter, LinkedIn, News, RSS, scraper)
  consumers/          Raw event consumer stub
  config/             kafka_config.py — bootstrap servers, topic names, retry helpers

etl/
  dags/               Airflow DAGs: semantic_enrichment, golden_record, calibration
  tasks/              llm_classifier.py, db_writer.py, entity_extractor.py, deduplicator.py
  prompts/            classification_prompt.txt — never hardcoded in Python

streaming/
  classifier_stream.py   Kafka Streams-style micro-batch LLM classifier (< 30 s)
  mpi_stream.py          In-memory rolling window MPI recomputation
  golden_record_stream.py  MPI threshold trigger → Golden Record generation
  _offsets.py            kafka_stream_offsets DB helper (exactly-once)

predictive/
  mpi_calculator.py      MPI formula with configurable weights
  golden_record_generator.py
  threshold_monitor.py   Batch-path polling fallback
  threshold_calibrator.py  Precision/recall calibration → proposals
  mpi_archiver.py        Historical baseline queries

integrations/
  audience_mapper.py     Topic cluster → audience segment mapping
  google_ads.py          Google Ads API (custom audiences, bid adjustments)
  meta_ads.py            Meta Graph API (custom audiences)
  performance_collector.py  CTR/conversions collection 24 h post-sync

alerting/
  notifier.py            Slack webhook, generic webhook, SMTP email alerts
  config.py              Alert rule loading from alert_rules DB table

playbooks/              (loaded from config/playbooks.json at runtime)

api/
  main.py               FastAPI app, router registration
  routers/              signals, mpi, segments, alerts, auth, history,
                        performance, playbooks

dashboard/
  src/components/       HeatMap, TrendCard, MpiGauge, ActiveSegments,
                        PerformancePanel, PlaybookPanel

config/
  mpi_weights.json      MPI component weights (no restart needed)
  source_weights.json   Per-source signal multipliers (no restart needed)
  streaming.json        Streaming pipeline parameters (restart required)
  audience_mapping.json  Cluster → ad audience attributes
  playbooks.json        Playbook definitions and action chains
  rss_feeds.json        RSS/Atom feed list

alembic/versions/
  001 — initial schema (enriched_signals, golden_records)
  002 — alert_rules
  003 — mpi_history
  004 — source_weights_log
  005 — api_keys
  006 — audience_sync_log
  007 — playbook_runs
  008 — performance_events, calibration_proposals
  009 — kafka_stream_offsets

tests/
  unit/                 No Docker required
  integration/          Require docker-compose up -d (marked @pytest.mark.integration)
```

## Running Tests

```bash
# Install dev dependencies
pip install -r requirements-dev.txt

# Unit tests only (no Docker required)
pytest tests/unit/ -v

# Integration tests (requires docker-compose up -d + alembic upgrade head)
pytest tests/integration/ -v -m integration

# Specific module
pytest tests/unit/test_mpi_calculator.py -v
pytest tests/integration/test_classifier_stream.py -v -m integration

# Lint + format
ruff check .
black --check .
```
