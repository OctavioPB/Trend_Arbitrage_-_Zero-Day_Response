# Engineering decisions

> Technical reference for [Trend Arbitrage & Zero-Day Response](../README.md).

## Engineering Decisions

### 1. Kafka as the ingestion safety valve

All six producers write to Kafka regardless of downstream throughput. If the LLM API slows down or Airflow is restarting, producers keep running and messages accumulate in the topic. This means ingestion uptime is decoupled from processing uptime — the most important property for a real-time intelligence system.

Kafka is also the handoff point between batch and streaming paths: both modes consume `raw_signals`; the switchover requires no producer changes.

### 2. Dual-mode pipeline: batch and streaming

The Airflow batch path was the baseline v1 implementation. The streaming path (F8) was added as an opt-in upgrade rather than a replacement. Rationale:

- The batch path is simpler to operate and debug; streaming adds operational complexity
- Teams can validate the streaming path in a staging environment before switching production
- `ENRICHMENT_MODE=batch` is the safe default; streaming is explicitly activated
- Rolling back streaming requires one env var change and a container stop — no schema rollback

### 3. One detection path for batch, streaming and replay

`MPIStream` used to keep its own in-memory window and could disagree with the batch path. All modes now call `predictive/detection.py`, which reads the window from PostgreSQL. `enriched_signals` messages act as a trigger: evaluation runs at most every 30 seconds and at least every 5 minutes (`detection_min_interval_seconds`, `detection_max_interval_seconds`).

Trade-off: each evaluation costs a few indexed queries, but a restart loses nothing and replay measures the code that actually runs.

### 4. MPI change threshold

`MPIStream` publishes an `mpi_update` when the MPI moves by at least 0.05 (`mpi_change_threshold`) or the topic raises an alert. The minimum evaluation interval prevents thrashing during bursts.

### 5. LLM classification is advisory, not authoritative

Every classification result stores `confidence` and `reasoning`. Signals with `confidence < 0.6` are flagged for human review but not dropped — the system never silently discards data. A failed classification is stored as `classification_status="failed"` and retried, so an outage cannot look like a quiet market. This design means the LLM is a signal enhancer, not a gatekeeper.

### 6. Golden Record cooldown

`GoldenRecordStream` tracks the last generation time per cluster in memory. If a cluster's MPI oscillates around the threshold (0.72 → 0.68 → 0.74 within 2 minutes), only one Golden Record is generated. Cooldown default is 5 minutes, configurable in `streaming.json`. That cooldown resets on restart, so `GOLDEN_RECORD_COOLDOWN_MINUTES` (default 60) is also checked in the database.

### 7. Source weight multipliers reloaded every call

`load_source_weights()` reads `config/source_weights.json` on every MPI computation. This means a weight change to "news" sources (currently 1.2) takes effect on the next signal without a restart. The file is small (~200 bytes) and the stat/read cost is negligible compared to the LLM API calls dominating latency.

The performance feedback loop (F7) can write updated weights atomically via `tmp_file.replace(target)` — no partial-write window where the calculator would read a corrupted file.

### 8. Calibration proposals require human approval

`ThresholdCalibrator` writes suggestions to `calibration_proposals` with `status="pending"`. Weights can be applied via `POST /performance/apply-proposal/{id}`. The `MPI_THRESHOLD` is returned as a note — it requires a manual `.env` update and process restart. This is intentional: automatic threshold changes to a live marketing system would be high-risk, especially early in the feedback loop's life when sample sizes are small (minimum 30 Golden Records required before any proposal is generated).

### 9. Exactly-once semantics without Kafka transactions

Kafka transactions add significant complexity and require a specific broker configuration. Instead the system achieves the same effect with three complementary mechanisms:

1. **Manual offset commits** — Kafka offset committed only after the DB write succeeds. A crash between write and commit causes re-processing on restart.
2. **Idempotent DB inserts** — `INSERT INTO enriched_signals … ON CONFLICT (event_id) DO NOTHING`. Re-processing a batch is a no-op.
3. **Secondary offset store** — `kafka_stream_offsets` table stores the committed position. If the Kafka consumer group state is lost (broker restart, group ID change), the consumer seeks to the DB-stored position.

### 10. JWT auth with rate limiting

The FastAPI API requires a JWT bearer token for all non-public routes. Tokens are issued via OAuth2 password grant (`POST /auth/token`). Rate limits (60 req/min read, 20 req/min write) are applied per IP at the middleware layer — not per user, which is acceptable for an internal tool assumption.

API keys for machine-to-machine access (e.g., ad platform webhooks) are stored in the `api_keys` table and validated separately from user JWTs.
