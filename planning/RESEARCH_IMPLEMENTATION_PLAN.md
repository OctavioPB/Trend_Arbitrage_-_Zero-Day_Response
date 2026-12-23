# Research Implementation Plan (R0–R9)

> Turns [docs/RESEARCH.md](../docs/RESEARCH.md) into buildable phases that run on local LLMs. Continues [PLAN.md](PLAN.md) after F8. Written 2026-12-22.

## Overview

| Phase | Goal | Size | Depends on |
|---|---|---|---|
| **R0** | Repair defects so the pipeline produces correct output | M | None |
| **R1** | Run classification on local Qwen and Gemma | M | R0 |
| **R2** | Measure: labels, replay harness, shadow mode | M | R1 |
| **R3** | New surge detector, baseline and direction | M | R2 |
| **R4** | Semantic topic clustering | M | R2 |
| **R5** | Authenticity filter | M | R0 |
| **R6** | Arbitrage Gap score | M | R3, R4 |
| **R7** | Calibrated confidence and review queue | S | R2 |
| **R8** | Incrementality holdouts | L | R3, live campaigns |
| **R9** | Decay-based expiry and source lead-lag | M | R4, enough real history |

**S** is one module, **M** is several modules or a migration, **L** is a new subsystem or outside dependency.

**First milestone: R0 + R1 + R2.** It restores the pipeline, removes the API cost and shows how early the system really is. R3 onward should be reconsidered using those results.

**Baseline on 2026-12-22:** all 272 unit tests pass. Integration tests were not run.

---

## Local LLM design

### Measured on this machine

RTX 5060 (8 GB VRAM), 32 GB RAM, Ollama 0.40.13, using the project's real classification prompt with a forced JSON schema.

| | Qwen3 4B (`qwen3:4b-instruct-2507-q4_K_M`) | Gemma 4 26B (`gemma4:26b-a4b-it-qat`) |
|---|---|---|
| Fits on the GPU | 100% | 31%; the rest runs on the CPU |
| Load plus first answer | 6 s | 25 s |
| Throughput | **about 1,800 signals/hour** (2 parallel requests) | about 570 signals/hour (1 request) |
| Valid JSON | 14 of 14 | 10 of 10 |
| Correct category | 13 of 14 | 10 of 10 |
| Prompt injection test | **Failed:** obeyed it with confidence 1.0 | Passed: `noise` |
| Range of stated confidence | 0.87 to 1.0 | 0.95 to 1.0 |

This is a smoke test on a few hand-written signals, not an accuracy estimate. Gemma ran out of time after 10 of the 16. R2 provides the real evaluation.

### What this means for the design

1. **Qwen classifies every signal.** It is fast enough and stays on the GPU.
2. **Gemma verifies before anything happens.** It checks only clusters about to become a Golden Record.
3. **Escalate by consequence, not by low confidence.** Qwen was fully confident when it was fooled, and neither model stated a confidence below 0.87. The current `confidence < 0.6` rule would almost never fire.
4. **Avoid model switching.** Both models do not fit on the GPU together. During testing, reloading Gemma with a different context size crashed Ollama with a CUDA error. Use one fixed set of options per model.
5. **Spending limits stay in ordinary code.** Neither model may set bids or budgets.

### Role of each model

| Task | Model | When |
|---|---|---|
| Classify each signal | Qwen | Continuous |
| Embed signals for clustering | `bge-m3` (already installed), on the CPU | Continuous |
| Verify a cluster before a Golden Record | Gemma | On alert |
| Name clusters and write content briefs | Gemma | On alert, same request where possible |
| Pre-label the evaluation set | Gemma | Offline |
| Decide the correct label | **A person** | Offline |
| Optional comparison or overflow | Claude | Off by default |

If Gemma is unavailable, the Golden Record is still created but marked `unverified`, and automatic bid changes are blocked. A failure must delay spending, not signals.

### Configuration

```bash
LLM_PROVIDER=ollama                         # ollama | anthropic
OLLAMA_BASE_URL=http://localhost:11434      # containers: http://host.docker.internal:11434
LLM_CLASSIFIER_MODEL=qwen3:4b-instruct-2507-q4_K_M
LLM_VERIFIER_MODEL=gemma4:26b-a4b-it-qat
EMBEDDING_MODEL=bge-m3:latest
OLLAMA_NUM_CTX=4096                         # keep fixed; changing it forces a reload
OLLAMA_MAX_PARALLEL=2
LLM_MODEL=claude-haiku-5-5                  # used only when LLM_PROVIDER=anthropic
```

---

## R0 — Repair

**Goal:** One known signal travels correctly from Kafka to a Golden Record in both batch and streaming modes.

### Deliverables

| Problem | Change |
|---|---|
| The retired `claude-sonnet-4-20250514` is set in `.env` and is the default in the code | Replace it in `.env`, `.env.example`, `docker-compose.yml` and `llm_classifier.py` |
| Failed classifications are saved as `noise` | Save `classification_status = 'failed'` with an empty category. Let `deduplicator.py` and `db_writer.py` retry and update failed rows |
| `author` is queried but does not exist | Migration `010`: add `author`, `published_at`, `classification_status`, `classifier_model`; write them in `db_writer.py` |
| `collected_at` mixes publication and collection time | Producers set `published_at` separately; `collected_at` always means collection |
| Tag matching depends on letter case, and streaming does not lowercase cluster names | One shared `normalize_tag()` used in `entity_extractor.py`, `threshold_monitor.py` and `mpi_stream.py` |
| Streaming counts `noise` signals in the MPI, while batch excludes them | Apply the same category filter in `mpi_stream.py` |
| Threat clusters can get buying advice and bid increases | Pass the category mix to `_make_recommended_action` and `playbooks/engine.py`; block bid increases on threat-led clusters |
| The Airflow image appears to run Python 3.8, but the project needs 3.11 | Confirm, then pin `apache/airflow:2.8.4-python3.11` |
| One group of unit tests takes 78 s | Find the slow tests in the producer, news or calibrator files and remove real waiting |

### Acceptance criteria

- A new integration test runs on a database built only from migrations and passes in both modes.
- With the LLM stopped, no signal is stored as `noise`, and failed signals are classified once it returns.
- A threat-led cluster never produces a bid increase, covered by a test.
- All existing unit tests pass.

---

## R1 — Local LLM provider

**Goal:** Classification runs fully on local models, with a switch back to Claude.

### Deliverables

- `etl/llm/base.py`: a small `LLMProvider` interface with `classify()` and `verify_cluster()`
- `etl/llm/ollama_provider.py`: calls Ollama's `/api/chat` with a JSON schema generated from `ClassificationResult`, temperature 0 and thinking off
- `etl/llm/anthropic_provider.py`: the existing Claude code, moved
- `etl/tasks/llm_classifier.py`: keeps `classify_batch` and `classify_batch_sync`, so the DAG and stream callers do not change
- `etl/prompts/verification_prompt.txt`: Gemma's cluster check. It returns a verdict, a category, a short name and the IDs of the supporting signals
- **Limits:** at most 2 parallel requests, a timeout, one retry after a server error, then mark as `failed`
- **Injection defense:** wrap post text in clear data markers; add injection examples to the tests
- **Compose:** `extra_hosts: host.docker.internal:host-gateway` for Airflow and streaming services
- **Health:** report failure rate, share of noise and queue delay; alert when failures exceed 5%

### Acceptance criteria

- 200 varied signals finish with at least 99% valid output and no crash.
- Sustained Qwen throughput is at least 1,500 signals per hour. Extra traffic waits in Kafka without blocking ingestion.
- Every signal ID cited by Gemma exists in the cluster, checked in code.
- Stopping Ollama mid-run loses no signals.
- No classification leaves the machine when `LLM_PROVIDER=ollama`.

### Risks

- **Ollama may crash on model reload.** Use fixed options and retry once. If it recurs, run Gemma on the CPU only and measure the slowdown.
- **Switching costs time.** One Qwen-to-Gemma-to-Qwen cycle adds about 30 seconds of loading. Group verifications instead of switching for each one.

---

## R2 — Measure

**Goal:** Know the current system's accuracy, lead time and false-alert rate before changing the algorithm.

### Deliverables

- **Labels:** migration `011` adds `signal_labels`. Gemma suggests labels and a person confirms or corrects each one. Target 300 signals: 200 random and 100 difficult (Spanish, sarcasm, complaints about competitors, injections).
- **Blind check:** label 50 signals without seeing Gemma's suggestion, to measure how much the suggestion influences people.
- `evaluation/classifier_eval.py`: compares Qwen, Gemma and optionally Claude on accuracy, errors per category and calibration
- `evaluation/replay.py`: replays stored signals in arrival order through any detector
- `evaluation/synthetic.py`: a permanent, seeded version of the simulation in RESEARCH.md
- **Decision log:** migration `012` adds `detector_decisions`, storing every evaluation with detector version and settings, including those that did not alert
- **Shadow mode:** new detectors write decisions but never create Golden Records

### Acceptance criteria

- One command produces a report with precision, recall, lead time and false alerts per day.
- The same data and settings always give the same report.
- The report states how much real data it used and refuses to give a verdict below a minimum.

### Decision gate

| Result | Action |
|---|---|
| Qwen is within 5 points of Gemma on opportunity and threat recall | Keep the design |
| Qwen is 5 to 15 points behind | Improve the prompt with labeled examples, then test again |
| Qwen is more than 15 points behind | Send all non-noise signals to Gemma if volume is under about 400 per hour; otherwise use a hosted model |

**Start collecting real signals as soon as R0 is done.** Replay, R3 and R9 depend on weeks of history that cannot be created later. Demo data is not a substitute.

---

## R3 — Surge detector and direction

**Goal:** Far fewer false alerts without losing useful lead time.

### Deliverables

- `predictive/baseline.py`: Gamma-Poisson baseline that includes empty windows, excludes the last few hours, and adjusts for hour and weekday once history allows
- `predictive/surge_detector.py`: CUSUM with configurable surge factor and threshold in `config/detector.json`, reloaded without a deploy
- A 5-minute timer in `mpi_stream.py`, so quiet periods are also counted
- **Direction score** from -1 to +1, weighted by confidence
- **New classifier fields:** `sentiment_target` (own brand, competitor, category) and `intent_stage`
- The MPI stays as a display score. `DETECTOR=mpi|cusum` chooses which one raises alerts

### Acceptance criteria

- **Synthetic, steady traffic:** at most 1 false alert per cluster per day at 5, 20 and 60 signals per hour.
- **Synthetic, 3x surge at 20 signals per hour:** at least 95% detected within 2 hours, with a median delay of 20 minutes or less.
- **Replay on real data:** higher precision than the MPI, with median lead time no more than 15 minutes worse.
- Batch and streaming give the same decisions on the same data.
- An angry post about a competitor raises direction toward opportunity.

**Known risk.** Bursty traffic raised CUSUM false alerts to between 0.5 and 4.9 per day in simulation. If real traffic behaves this way, raise the threshold or move to a negative binomial model, using replay to choose.

---

## R4 — Semantic clustering

**Goal:** "EV charging" and "electric vehicle chargers" count as one topic, in English and Spanish.

### Deliverables

- `etl/tasks/embedder.py`: `bge-m3` on the CPU, so it does not push Qwen off the GPU
- `predictive/topic_clusters.py`: joins the nearest active cluster or opens a new one
- Migration `013`: `topic_clusters` with a permanent ID, a display name, a center and merge history
- Clusters identified by ID in the MPI, baselines and Golden Records; Gemma supplies the display name

**Storage choice.** RESEARCH.md suggests `pgvector`. Start with plain arrays and NumPy instead: only the active clusters need comparing, and this avoids replacing the PostgreSQL image. Add `pgvector` if searching all past signals becomes necessary.

**Known risk.** Short tags alone are not enough. In a quick test, "switching providers" and "subscription churn" scored 0.57, while the unrelated "e-bike battery safety" and "ev charging" scored 0.63. **No single cutoff separates those pairs**, so embed the full post together with its tags and tune the cutoff on labeled pairs.

### Acceptance criteria

- At least 200 hand-labeled pairs, with 90% precision on "same topic" and better recall than exact tag matching.
- Replay shows earlier or equal alerts compared with exact tags.
- Renaming a cluster does not reset its baseline.

---

## R5 — Authenticity filter

**Goal:** Copied articles and coordinated accounts cannot trigger spending.

### Deliverables

- **First rule, small and immediate:** require at least 3 independent authors and 2 sources before any automatic bid change. Set in `config/playbooks.json`
- `etl/tasks/near_duplicates.py`: MinHash matching. Copies are kept but count as one piece of evidence
- Migration `014`: `duplicate_group_id` and an authenticity score
- Coordination check for accounts sharing unusually similar text, links and timing

### Acceptance criteria

- 30 copies of one article count as one signal with a spread of 30.
- 50 near-identical posts from new accounts create a review item, not a bid change.
- Results are shown as "needs review", never as an accusation.

The first rule needs only R0 and should ship with it if ad accounts are connected.

---

## R6 — Arbitrage Gap

**Goal:** Rank topics by rising demand that competitors have not yet reached.

### Deliverables

- `ingestion/saturation/gdelt_volume.py`: coverage volume from GDELT's timeline mode; the existing producer only fetches article lists
- `config/company_profile.json`: a short product description, embedded to score relevance
- `predictive/arbitrage_gap.py`: `P(surge) × relevance × (1 − saturation)`, keeping each part visible
- API field plus a demand-versus-saturation chart, limited to the rolling window
- Exclude Meta's `impression_share`, which is impressions divided by 1 million and not a real share

### Acceptance criteria

- When a source is missing, saturation shows as *unknown*, never as zero.
- Marketers can see why a topic ranks highly.
- In replay, topics with a high gap have a longer lead time than topics ranked by surge alone. **If not, do not use the score to trigger actions.**

---

## R7 — Calibrated confidence

**Goal:** A stated confidence of 0.8 means correct about 80% of the time.

### Deliverables

- `evaluation/calibration.py`: fits a correction for each model from R2 labels
- `calibrated_confidence` stored beside the raw value
- Review queue in the dashboard, including a random share of high-confidence signals
- Review cutoff based on a target rate of missed opportunities

### Acceptance criteria

- Calibration error falls on labels not used for fitting.
- Changing model or prompt marks the calibration as outdated.

**Known risk.** Both models gave a narrow range of high confidence. If that holds on real labels, confidence may carry too little information to calibrate. Use agreement between Qwen and Gemma instead.

---

## R8 — Incrementality holdouts

**Goal:** Prove whether acting early makes money.

### Deliverables

- Migration `015`: record the random group for each qualifying Golden Record: act now, act later or do not act
- Sample size calculation before launch
- Analysis with confidence intervals, pooled across Golden Records
- The calibrator stops treating CTR as proof of success

### Acceptance criteria

- Groups are assigned before any action and cannot be changed afterward.
- The report can say "not enough evidence".

**Requires** live ad accounts, a budget and approval from the business to withhold action on some opportunities. Do not start without them.

---

## R9 — Expiry and lead-lag

**Goal:** Expiry reflects how trends actually fade, and early sources count for more.

### Deliverables

- Simple expiry first: median duration of past trends with a similar early shape
- Hawkes model as a challenger, adopted only if it wins in replay
- A table showing which source usually moves first, by topic type, using `published_at`

### Acceptance criteria

- Start only with at least 50 completed real trends.
- Expiry predictions beat the current 1-to-8-hour formula on trends not used for fitting.

---

## Deferred

| Item | Revisit when |
|---|---|
| Adaptive playbook selection (bandits) | R8 shows a measured effect and there are hundreds of decisions |
| Google Trends API | Alpha access is granted |
| Fine-tuning Qwen | R2 shows a gap that prompting cannot close, and licensing of the training text is clear. Reddit content reportedly needs explicit permission for training |

## Decisions needed from the project owner

| Decision | Needed before | Suggested default |
|---|---|---|
| May failed classifications be stored as `failed` instead of `noise`? This changes a coding standard in `AGENTS.md` and `planning/CLAUDE.md` | R0 | Yes, and update both files. The `noise` fallback is what hid the retired model |
| May any signal text go to a hosted model? | R1 | No; local only |
| How many false alerts per day are acceptable? | R3 | 1 per cluster, 5 overall |
| What counts as "the market noticed"? | R2 | GDELT coverage volume, because it is already accessible |
| Is the use commercial? | Collecting Reddit data at scale | Confirm terms with Reddit first |
| Will live ad accounts be connected? | R8 | No; keep playbooks in dry-run mode |

## Definition of done for every phase

- Unit tests for new logic, plus one integration test when a table or topic changes
- Schema changes only through Alembic, each with a tested downgrade
- New behavior behind a setting, so the previous behavior can be restored without a deploy
- Prompts in `etl/prompts/`, never in Python
- `docs/pipeline.md` and `docs/data_dictionary.md` updated

## Status

Updated 2026-12-22.

| Phase | Status | Still open |
|---|---|---|
| R0 Repair | Built and tested | Run with real Kafka and Airflow |
| R1 Local LLM provider | Built and tested with the real models | |
| R2 Measure | Tools built and tested | 300 human labels; at least 14 days of real signals |
| R3 Surge detector | Built; passes the synthetic criteria; in shadow mode | Replay on real signals, then `DETECTOR=cusum` |
| R4 Semantic clustering | Built; off by default | Confirm the 0.66 cutoff on real labeled pairs, then `CLUSTERING_MODE=semantic` |
| R5 Authenticity filter | Built and tested | Tune limits on real campaigns |
| R6 Arbitrage Gap | Built; guidance only | A successful live GDELT lookup; a company description; the lead-time comparison |
| R7 Calibrated confidence | Built and tested | Depends on the R2 labels |
| R8 Incrementality holdouts | Not started | Live ad accounts, budget and business approval |
| R9 Expiry and lead-lag | Not started | At least 50 completed real trends |

**First clustering measurement:** 32 hand-written posts on 8 deliberately similar topics, in English and Spanish. Grouping by first tag linked 10% of related pairs at 71% precision. Grouping by meaning at 0.66 linked 52% at 100% precision. The cutoff was chosen on the same posts, so expect real results to be somewhat worse.

**Differences from the plan:** clusters live in `etl/tasks/topic_assigner.py`; suggestions in the review queue come from the classifier rather than Gemma, which measures the model actually in use; calibration is part of `evaluation/classifier_eval.py`.
