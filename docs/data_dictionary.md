# Data Dictionary

## enriched_signals

| Column | Type | Nullable | Description |
|---|---|---|---|
| id | UUID | NO | Primary key, auto-generated |
| event_id | UUID | NO | Unique ID from the raw event; prevents duplicate processing |
| source | TEXT | NO | `reddit`, `twitter`, `news`, `rss`, `linkedin`, or `scraper` |
| collected_at | TIMESTAMPTZ | NO | When the raw event was captured by the producer |
| enriched_at | TIMESTAMPTZ | YES | When LLM classification completed; defaults to NOW() |
| category | TEXT | YES | `opportunity`, `threat`, or `noise`; NULL when classification failed |
| confidence | NUMERIC(4,3) | YES | LLM confidence score 0.000–1.000 |
| topic_tags | TEXT[] | YES | Array of keyword/topic labels extracted by the classifier |
| sentiment | TEXT | YES | `positive`, `negative`, or `neutral` |
| urgency | TEXT | YES | `low`, `medium`, or `high` |
| engagement_score | NUMERIC(10,4) | YES | Platform-native engagement signal (upvotes, retweets, etc.) |
| raw_text | TEXT | YES | Original text from the source |
| url | TEXT | YES | Source URL |
| reasoning | TEXT | YES | One-sentence LLM explanation of the classification |
| author | TEXT | YES | Account or publication that posted it |
| published_at | TIMESTAMPTZ | YES | When it was published; NULL when the source does not say |
| classification_status | TEXT | NO | `ok` or `failed`; failed rows are retried |
| classification_attempts | INTEGER | NO | Number of classification attempts |
| classifier_model | TEXT | YES | Model that classified it; NULL for demo and older rows |
| calibrated_confidence | NUMERIC(4,3) | YES | Confidence corrected with human labels; NULL until calibrated |
| topic_cluster | TEXT | YES | Topic the signal belongs to |
| sentiment_target | TEXT | YES | `own_brand`, `competitor`, `category`, or `none` |
| intent_stage | TEXT | YES | `none`, `complaining`, `comparing`, or `ready_to_switch` |
| minhash | BIGINT[] | YES | Text fingerprint used to find copies |
| duplicate_of | UUID | YES | `event_id` of the first copy of this text |

## golden_records

| Column | Type | Nullable | Description |
|---|---|---|---|
| id | UUID | NO | Primary key, auto-generated |
| created_at | TIMESTAMPTZ | YES | When this record was generated; defaults to NOW() |
| topic_cluster | TEXT | NO | Topic label that triggered the MPI threshold |
| mpi_score | NUMERIC(4,3) | YES | MPI score at time of generation (0.000–1.000) |
| signal_count | INTEGER | YES | Number of enriched signals in the window for this cluster |
| audience_proxy | JSONB | YES | Inferred audience attributes: subreddits, handles, site sections |
| recommended_action | TEXT | YES | Suggested marketing action |
| expires_at | TIMESTAMPTZ | YES | When this opportunity is considered stale (velocity-decay based) |
| display_name | TEXT | YES | Readable topic name suggested by the verifier |
| verification_status | TEXT | NO | `verified`, `unverified`, or `rejected` |
| evidence | JSONB | YES | Authors, sources, direction, copies, review reasons and the verifier's verdict |

## signal_labels

One row per signal and person. `category` is the person's decision; `suggested_category` is what the model said; `blind` is true when that was hidden while deciding.

## detector_decisions

Every evaluation of both detectors, one row per 5 minutes, topic and detector. `alerted` is what it decided; `active` tells whether it was allowed to act.

## topic_clusters

Used when `CLUSTERING_MODE=semantic`. The key is permanent; the display name can change without affecting baselines.

## saturation_snapshots

How crowded a topic was (0 to 1) at a point in time, per source. `saturation` is NULL when the source could not answer.
