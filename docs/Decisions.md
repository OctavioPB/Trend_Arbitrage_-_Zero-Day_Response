# Engineering Decisions — Trend Arbitrage & Zero-Day Response

**Author:** Octavio Pérez Bravo  
**Purpose:** Complete justification of every architectural, algorithmic, and implementation decision made in this project. Written to be presented to a technical audience.

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [System Architecture](#2-system-architecture)
3. [Message Broker — Apache Kafka](#3-message-broker--apache-kafka)
4. [Pipeline Orchestration — Apache Airflow](#4-pipeline-orchestration--apache-airflow)
5. [LLM Integration — Local Models, Claude Optional](#5-llm-integration--local-models-claude-optional)
6. [Relational Database — PostgreSQL](#6-relational-database--postgresql)
7. [Database Schema Design](#7-database-schema-design)
8. [Database Migrations — Alembic](#8-database-migrations--alembic)
9. [Connection Pooling — psycopg2 ThreadedConnectionPool](#9-connection-pooling--psycopg2-threadedconnectionpool)
10. [REST API Framework — FastAPI](#10-rest-api-framework--fastapi)
11. [API Design — Routing and Structure](#11-api-design--routing-and-structure)
12. [Authentication — Dual JWT + API Key System](#12-authentication--dual-jwt--api-key-system)
13. [Authorization — Scope-Based Access Control](#13-authorization--scope-based-access-control)
14. [Rate Limiting — Fixed-Window Redis Algorithm](#14-rate-limiting--fixed-window-redis-algorithm)
15. [In-Memory Cache — Redis](#15-in-memory-cache--redis)
16. [MPI Algorithm — Market Pressure Index](#16-mpi-algorithm--market-pressure-index)
17. [Signal Classification — Category and Sentiment](#17-signal-classification--category-and-sentiment)
18. [Golden Record Generation Logic](#18-golden-record-generation-logic)
19. [Performance Feedback Loop and Calibration](#19-performance-feedback-loop-and-calibration)
20. [Alert Rules — Multi-Channel Notification](#20-alert-rules--multi-channel-notification)
21. [Playbooks — Automated Action Chains](#21-playbooks--automated-action-chains)
22. [WebSocket — Real-Time Heatmap Push](#22-websocket--real-time-heatmap-push)
23. [Dual Enrichment Mode — Batch vs. Streaming](#23-dual-enrichment-mode--batch-vs-streaming)
24. [Dashboard Frontend — React + Vite](#24-dashboard-frontend--react--vite)
25. [Frontend State Management](#25-frontend-state-management)
26. [Demo Mode and Synthetic Data Seeding](#26-demo-mode-and-synthetic-data-seeding)
27. [Signal Personalization — Cluster Configuration](#27-signal-personalization--cluster-configuration)
28. [Infrastructure — Docker Compose](#28-infrastructure--docker-compose)
29. [Port Strategy](#29-port-strategy)
30. [Launcher Script — demo.ps1](#30-launcher-script--demops1)
31. [Configuration Files — External JSON](#31-configuration-files--external-json)
32. [Error Handling Strategy](#32-error-handling-strategy)
33. [Security Decisions](#33-security-decisions)
34. [Decisions Not Made — Deliberate Omissions](#34-decisions-not-made--deliberate-omissions)
35. [Summary Trade-Off Table](#35-summary-trade-off-table)

---

## 1. Project Overview

Trend Arbitrage & Zero-Day Response is a real-time marketing intelligence system. It ingests raw signals from multiple data sources (Reddit, Twitter, news, LinkedIn, RSS feeds, web scrapers), enriches them with an LLM-based classifier, computes a proprietary **Market Pressure Index (MPI)** score per topic cluster, and surfaces high-pressure clusters as **Golden Records** — actionable audience segments that can be pushed to advertising platforms.

The system is designed around three operational goals:
- **Speed:** detect emerging market shifts within minutes, not hours.
- **Accuracy:** filter noise from signals using semantic classification rather than keyword matching.
- **Actionability:** translate detected pressure into automated ad campaigns, bid adjustments, and content briefs.

---

## 2. System Architecture

### Decision: Event-Driven Pipeline with a Shared Message Bus

The entire data flow is built around a producer/consumer model using Apache Kafka as the central nervous system. Raw signals are produced to Kafka, consumed by an enrichment layer, and re-published as enriched events consumed by downstream aggregators.

**Why event-driven over a request/response pipeline:**
A direct synchronous chain (ingest → classify → store → display) creates a fragile, tightly-coupled system. If the LLM classifier is slow or unavailable, the entire pipeline stalls. An event-driven architecture decouples each stage. The producer does not wait for the consumer. Each stage reads from Kafka at its own pace and publishes results to the next topic.

**Why a shared bus over point-to-point queues:**
Point-to-point messaging requires a queue per consumer pair. As the number of subscribers grows (e.g., the MPI aggregator, the alert dispatcher, and the audience sync layer all consume enriched signals), the fan-out becomes unmanageable. Kafka's publish/subscribe model allows any number of consumer groups to read the same topic independently, each maintaining its own offset. Adding a new subscriber requires no changes to the producer.

### Architecture Layers

```
Data Sources → [Kafka: raw_signals] → Enrichment (Airflow DAG / Streaming)
            → [Kafka: enriched_signals] → MPI Aggregator → [PostgreSQL]
            → Alert Dispatcher → Slack / Webhook / Email
            → Audience Sync → Google Ads / Meta
            → FastAPI → React Dashboard (WebSocket + REST)
```

---

## 3. Message Broker — Apache Kafka

### Decision: Apache Kafka 7.5 (Confluent Distribution) over RabbitMQ or Redis Pub/Sub

**Apache Kafka** was chosen as the message broker for all inter-service communication.

**Why Kafka over RabbitMQ:**
RabbitMQ is a traditional message broker designed for task queues with delivery guarantees. It excels at work distribution (round-robin to consumers) but does not support event replay. In this system, if the LLM enrichment service goes offline for 30 minutes, it must be able to reprocess the signals it missed. Kafka's durable, ordered log enables this by retaining messages for a configurable period. RabbitMQ deletes acknowledged messages; Kafka does not.

**Why Kafka over Redis Pub/Sub:**
Redis Pub/Sub is fire-and-forget: if no subscriber is listening at the moment a message is published, the message is lost. This is unacceptable in a data pipeline where enriched signals must survive temporary outages of downstream consumers.

**Topic Configuration Decisions:**

| Topic | Partitions | Retention | Rationale |
|-------|-----------|-----------|-----------|
| `raw_signals` | 3 | 168 hours | 3 partitions allow 3 parallel enrichment workers; 7-day retention for replay |
| `enriched_signals` | 3 | 168 hours | Multiple consumers (MPI, alerts, audience sync) each need independent offsets |
| `mpi_update` | 3 | 168 hours | Dashboard can catch up after reconnect |
| `golden_record_ready` | 1 | 168 hours | Only consumed by audience sync; no parallelism needed |

**Why 3 partitions, not 1 or 10:**
A single partition is a sequential bottleneck — only one consumer can read it at a time. Ten partitions in a single-broker development environment wastes resources and adds coordination overhead. Three partitions provide horizontal scalability for three enrichment workers (matching a typical LLM API rate limit tier) without over-engineering for a project still at the prototype stage.

**Why `replication-factor=1`:**
In production, every Kafka topic should have a replication factor of at least 3 for fault tolerance. A factor of 1 is used here because this is a single-broker development cluster. There is no second broker to hold a replica. This is an explicit cost-vs-correctness trade-off acceptable for development, and it is documented so that it is not overlooked in a production deployment.

**Why Confluent's distribution over Apache Kafka directly:**
The Confluent Docker image (`confluentinc/cp-kafka:7.5.0`) bundles the Schema Registry integration path and ships with a more opinionated default configuration for local development. It includes the `kafka-topics` CLI pre-installed in the image, which allows the Docker Compose `command` block to declaratively create all topics at startup using a single shell expression rather than a separate init container.

---

## 4. Pipeline Orchestration — Apache Airflow

### Decision: Airflow 2.8.4 with LocalExecutor over Prefect, Luigi, or a Custom Scheduler

**Apache Airflow** orchestrates the three main data pipelines: semantic enrichment (every 5 minutes), golden record generation (every 5 minutes), and threshold calibration (weekly, Monday 09:00 UTC).

**Why Airflow over a custom cron job:**
A raw `cron` entry calling a Python script provides no visibility into execution history, no retry logic, no task-level dependency management, and no web UI for manual triggering or backfill. Airflow provides all of these out of the box.

**Why Airflow over Prefect or Luigi:**
Prefect is a modern alternative with a cleaner Python API and a cloud-hosted orchestration plane. It would have been a reasonable choice. Airflow was selected because it is the industry-standard tool in enterprise data engineering roles. Familiarity with Airflow is a direct portfolio signal for data engineering positions. Luigi lacks an actively maintained web UI and is largely superseded.

**Why LocalExecutor over CeleryExecutor or KubernetesExecutor:**
`LocalExecutor` runs tasks as subprocesses on the Airflow scheduler's host. `CeleryExecutor` distributes tasks across a pool of Celery workers backed by a broker (typically Redis or RabbitMQ). `KubernetesExecutor` launches a pod per task. For a single-node development deployment, the additional infrastructure (Celery workers, another Redis queue) adds complexity without benefit. `LocalExecutor` is the correct choice until the task volume justifies a distributed worker pool.

**DAG Design Decisions:**

**Semantic Enrichment DAG (every 5 minutes):**
The pipeline is split into five tasks: `consume_raw → deduplicate → classify → write_db → publish_enriched`. Each task is isolated so that a failure in LLM classification does not prevent deduplication results from being committed. Kafka consumer offsets are committed only after `write_db` succeeds, ensuring that no signal is lost or double-counted on a retry.

**Batch size is configurable via `ETL_KAFKA_BATCH_SIZE` (default 100):** Larger batches mean fewer Kafka reads, but more signals to process again after a failure. 100 signals per batch is a practical balance for a 5-minute schedule.

**Golden Record DAG (every 5 minutes):**
MPI computation, archiving, golden record creation, alert dispatch, and audience sync are separate tasks because they have different failure semantics. A failure in audience sync (an external API call to Google Ads) should not roll back the MPI computation or the golden record creation. Each task is wrapped individually so that DAG success does not depend on every downstream platform being available.

**Calibration DAG (weekly, Monday 09:00 UTC):**
Weekly is sufficient because ad performance data (CTR, conversions) requires at least several days of impressions to be statistically meaningful. Running calibration daily would produce noisy, under-sampled proposals. A minimum of 30 measured outcomes is enforced before any proposal is generated; below this threshold, the task logs a warning and exits cleanly rather than producing a spurious recommendation.

---

## 5. LLM Integration — Local Models, Claude Optional

### Decision: Qwen Classifies, Gemma Verifies, Both Through Ollama; Claude Behind the Same Interface

**Why LLM classification over keyword matching or a fine-tuned classifier:**
Keyword matching produces brittle rules that require constant maintenance. "GPU shortage" matches an article about semiconductors but also a gaming forum post. A traditional fine-tuned classifier (e.g., BERT) requires labeled training data, a training pipeline, and periodic retraining as language evolves. A language model reads the text in context without labeled examples and can return structured JSON directly.

**Why local models by default:**
There is no fee per call and post text stays on the machine. The first version used `claude-sonnet-4-20250514`, which Anthropic retired on 2026-06-15; from then on its calls would fail. Model names are now configuration (`LLM_CLASSIFIER_MODEL`, `LLM_VERIFIER_MODEL`), and `LLM_PROVIDER=anthropic` switches to Claude with the model in `LLM_MODEL`.

**Why two models:**
Qwen3 4B fits in 8 GB of video memory and reads every signal. Gemma 4 26B is slower, so it reads only the topics that raised an alert. The two are not loaded at the same time.

**Why `LLM_MAX_TOKENS=512`:**
The classification task requires only a short structured response. 512 tokens is sufficient for this and prevents runaway outputs.

**Why one signal per call:**
Each signal is classified separately and concurrently, with `OLLAMA_MAX_PARALLEL` limiting the load on a local model. One bad response then affects one signal, and text in one post cannot influence the classification of another.

**Failures and retries:**
Responses are validated against a schema. Rate limits from the Claude API are retried with exponential backoff, and Ollama server errors are retried once. A classification that still fails is stored as `failed` and tried again later. It is never recorded as noise.

---

## 6. Relational Database — PostgreSQL

### Decision: PostgreSQL 16 Alpine over MySQL, SQLite, or a NoSQL Store

**Why PostgreSQL over MySQL:**
PostgreSQL's support for native `UUID` type, `TEXT[]` arrays, `JSONB` (binary JSON with indexing), and `TIMESTAMPTZ` (timezone-aware timestamps) eliminates the need for workarounds that MySQL requires. The MPI grid query uses `date_trunc` and interval arithmetic that PostgreSQL handles natively. `JSONB` supports GIN indexing for fast key lookups inside JSON fields (used for `audience_proxy` and `channels`), something MySQL's JSON type does not support as efficiently.

**Why PostgreSQL over SQLite:**
SQLite is file-based and uses table-level locking. FastAPI runs synchronous endpoints in a thread pool executor, meaning multiple requests can hit the database concurrently. SQLite would serialize all writes, destroying throughput. PostgreSQL uses row-level locking (MVCC — Multi-Version Concurrency Control), allowing reads and writes to proceed simultaneously without blocking each other.

**Why PostgreSQL over MongoDB or DynamoDB:**
The data in this system is relational. A `golden_record` is linked to `enriched_signals` by topic cluster. A `performance_event` references a `golden_record_id`. An `alert_rule` triggers based on `mpi_score` thresholds computed from `enriched_signals`. Expressing these relationships and querying across them requires joins, which relational databases execute with optimized query planners. A document store would force these relationships into application code.

**Why Alpine image:**
The `postgres:16-alpine` image is approximately 100MB smaller than `postgres:16`. In a project that already pulls Kafka, Zookeeper, Airflow, and Redis images, minimizing per-service footprint reduces total disk usage and startup time significantly.

---

## 7. Database Schema Design

### Core Design Principles

**UUIDs as primary keys, generated server-side:**
All primary keys use `UUID DEFAULT gen_random_uuid()`. This prevents primary key collisions in distributed inserts (multiple Airflow workers inserting simultaneously), allows client-side ID generation if needed in future, and avoids sequential integer leakage (an attacker who observes ID `123` can enumerate IDs `1` through `122`).

**`TIMESTAMPTZ` for all timestamps:**
All timestamp columns use `TIMESTAMP WITH TIME ZONE`. This stores timestamps in UTC internally and converts to the requesting session's timezone on output. Using `TIMESTAMP WITHOUT TIME ZONE` (the naive type) causes silent data corruption when servers are in different timezones or when daylight saving time transitions occur.

**`TEXT[]` arrays for simple lists, `JSONB` for variable-structure objects:**
- `topic_tags TEXT[]` in `enriched_signals`: a flat list of strings with no nesting. Array type allows direct `ANY()` filtering: `WHERE 'ai-chips' = ANY(topic_tags)`.
- `scopes TEXT[]` in `api_keys`: same pattern.
- `audience_proxy JSONB` in `golden_records`: contains nested objects (`{"sources": [...], "topic_tags": [...], "urgency": "..."}`) whose schema may evolve. JSONB supports this without requiring a schema migration.
- `channels JSONB` in `alert_rules`: each channel type (Slack, webhook, email) has a different set of credential fields. Storing as JSONB avoids a discriminated union table structure.

**Soft delete on `api_keys` (revoked flag):**
API keys are never physically deleted. Instead, `revoked = true` marks them as inactive. This preserves the audit trail — an administrator can inspect which keys existed, when they were last used, and when they were revoked. Hard deletes would make it impossible to answer "was this key ever issued?" after the fact.

**No foreign key constraints:**
Foreign key constraints enforce referential integrity at the database level, which is correct in theory. In practice, they complicate bulk inserts (rows must be inserted in dependency order), backfills (historical data may reference records that do not yet exist), and data pipelines that insert in parallel. Application-level checks (e.g., the alert dispatcher looks up golden records by topic cluster, not by foreign key ID) provide sufficient integrity for this system's access patterns.

**Indexing strategy:**
- `enriched_signals`: indexed on `collected_at` (time-range queries), `category` (filter by opportunity/threat/noise), `urgency`, and `source` (faceted filtering from the dashboard).
- `golden_records`: indexed on `expires_at` (the most frequent filter: `WHERE expires_at > NOW()`), `mpi_score` (sorting), and `topic_cluster` (join with alert rules).
- `api_keys`: indexed on `key_prefix` (the lookup optimization described in Section 12).
- `mpi_history`: indexed on `recorded_at` and `topic_cluster` (time-series queries by cluster name).

---

## 8. Database Migrations — Alembic

### Decision: Alembic over Raw SQL Files or Django ORM Migrations

**Why Alembic:**
Alembic is the standard migration framework for SQLAlchemy-based projects. It generates versioned migration scripts with `upgrade` and `downgrade` functions, allowing the schema to evolve without manually tracking which SQL has been applied to which environment. Each migration is an immutable, version-controlled artifact.

**Why not raw SQL files:**
A folder of `.sql` files requires an external tracking mechanism (typically a `schema_versions` table managed by a custom script) to know which files have already been applied. This reinvents what Alembic already provides, with the additional risk of human error in ordering or skipping files.

**Why not Django ORM migrations:**
This project uses FastAPI, not Django. Django's migration system is tightly coupled to its ORM (`django.db.models`). Using it outside Django would require importing the entire Django framework, which introduces hundreds of unnecessary dependencies and configuration overhead.

**Nine migrations covering:**
The migrations reflect the iterative development of the schema: initial tables (001), signal indexing (002), golden records (003), API key management (004), alert rules (005), MPI history archiving (006), performance tracking (007), playbook run history (008), and audience sync logging (009). This granularity means any migration can be rolled back independently without affecting adjacent tables.

---

## 9. Connection Pooling — psycopg2 ThreadedConnectionPool

### Decision: `ThreadedConnectionPool(minconn=1, maxconn=10)` over SQLAlchemy Engine

**Why a connection pool:**
Opening a PostgreSQL connection involves a TCP handshake, authentication, and session parameter negotiation. For a web API that handles many requests per second, opening a new connection per request would dominate request latency. A pool maintains a set of pre-opened connections that are borrowed per request and returned to the pool after use.

**Why `ThreadedConnectionPool` over `AsyncConnectionPool`:**
FastAPI supports both synchronous and asynchronous endpoints. The database-heavy endpoints in this project (`signals`, `segments`, `mpi`, `alerts`) are defined as synchronous `def` functions, not `async def`. FastAPI automatically runs synchronous endpoints in a thread pool executor, so they execute concurrently without blocking the async event loop. `ThreadedConnectionPool` is the correct choice for thread-based concurrency; `AsyncConnectionPool` (from `psycopg2-aio` or `asyncpg`) is needed only for true async/await database calls.

**Why `maxconn=10`:**
PostgreSQL's default `max_connections` is 100. Setting the application pool to 10 leaves headroom for Airflow DAGs (which also connect to PostgreSQL for its metadata database), Alembic migrations, and direct administrative connections. Ten concurrent database connections support the expected load for a single-instance deployment.

**Why `minconn=1`:**
`minconn=1` keeps at least one connection open at all times, preventing the first request after startup from waiting for a connection to be established. Setting `minconn` equal to `maxconn` (eager initialization) would open all 10 connections at startup, consuming database resources even during idle periods. `minconn=1` is a lazy initialization strategy that balances startup cost against resource usage.

**Context manager pattern (`with get_conn() as conn`):**
The `get_conn()` function is a `@contextlib.contextmanager`. On entry, it borrows a connection from the pool. On normal exit, it returns the connection. On exception, it rolls back any uncommitted transaction before returning the connection. This guarantees that no broken transaction state is ever returned to the pool, which would corrupt subsequent requests that reuse that connection.

---

## 10. REST API Framework — FastAPI

### Decision: FastAPI 0.111 over Flask, Django REST Framework, or aiohttp

**Why FastAPI over Flask:**
Flask is synchronous by default. Handling concurrent requests in Flask requires deploying multiple processes (via gunicorn) or using `gevent` monkey-patching, both of which add deployment complexity. FastAPI is built on Starlette, an ASGI framework, and handles concurrency natively via asyncio. It also provides automatic request validation via Pydantic models, automatic OpenAPI documentation generation, and dependency injection — features that require third-party extensions in Flask.

**Why FastAPI over Django REST Framework:**
Django REST Framework brings the entire Django ORM, template engine, admin interface, and session middleware — none of which are used in this project. The overhead of initializing and loading Django for a pure API backend is unnecessary. FastAPI is leaner and starts faster.

**Why FastAPI over aiohttp:**
aiohttp is a low-level async HTTP framework with no automatic validation, no dependency injection, and no OpenAPI generation. It requires significantly more boilerplate for the same functionality.

**The Starlette BaseHTTPMiddleware Issue:**
`RateLimitMiddleware` was disabled in production because `BaseHTTPMiddleware` consumes the raw request body stream as part of its wrapping mechanism. This breaks `request.form()` parsing downstream, causing all form-encoded POST requests (including `/auth/token`) to receive 422 Unprocessable Entity errors. The fix is to rewrite the middleware as pure ASGI (implementing `__call__(self, scope, receive, send)` directly), bypassing Starlette's body-buffering behavior. This is documented in code as a TODO.

**Lifespan context manager:**
The `@asynccontextmanager` lifespan function runs at application startup and shutdown. On shutdown, it calls `close_pool()` to cleanly release all PostgreSQL connections. Without this, connections in `TIME_WAIT` state can linger for minutes, blocking new connections to the database.

---

## 11. API Design — Routing and Structure

### Decision: Flat URL Hierarchy, No API Versioning

The API uses a flat prefix structure: `/signals`, `/mpi`, `/segments`, `/alerts`, `/auth`, `/clusters`, `/demo`, `/performance`, `/playbooks`, `/history`. There is no `/v1/` prefix.

**Why no versioning:**
API versioning (`/v1/`, `/v2/`) is appropriate when multiple versions must coexist simultaneously — typically because external clients (mobile apps, third-party integrations) cannot be updated atomically. In this system, the only client is the dashboard, which is deployed alongside the API. When the API changes, the dashboard is updated in the same deployment. Maintaining version prefixes without parallel version support adds URL complexity with no benefit.

**Why separate router modules per resource:**
Each resource (`signals`, `mpi`, `segments`, `alerts`) lives in its own `api/routers/<resource>.py` file. This separates concerns at the module level: the signals router does not import alert logic; the MPI router does not import authentication details beyond the scope check. When a bug is reported in segment listing, the relevant code is isolated to one ~100-line file.

**Dynamic SQL construction over ORM query building:**
The signals router constructs SQL queries dynamically from filter lists rather than using SQLAlchemy's ORM query builder. This is a deliberate choice: the generated SQL is human-readable, debuggable with `EXPLAIN ANALYZE`, and predictable in structure. ORM-generated queries can produce unexpectedly complex SQL (multiple joins, subqueries) that is difficult to optimize without understanding the ORM internals.

---

## 12. Authentication — Dual JWT + API Key System

### Decision: Both JWT Bearer Tokens and Prefixed API Keys in a Single Authorization Header

The system supports two authentication mechanisms, both using the `Authorization: Bearer <token>` header. The token type is discriminated by a `ta_` prefix: tokens starting with `ta_` are API keys; all others are JWTs.

**Why two mechanisms:**

| Use Case | Mechanism | Reason |
|----------|-----------|--------|
| Interactive dashboard login | JWT | Short-lived (30 min), no DB lookup, stateless |
| Long-running integrations (bots, CI/CD) | API key | Revocable, auditable, no password exposure |

A dashboard session that expires after 30 minutes is a feature, not a bug: it limits the window of exposure if a JWT is leaked. A bot that needs to call `/alerts` every 5 minutes cannot re-authenticate with a username/password on every call; it needs a stable, long-lived credential that can be revoked without changing the admin password.

**JWT Design (`HS256`, 30-minute expiry):**
HMAC-SHA256 is a symmetric algorithm: the same `API_SECRET_KEY` is used to both sign and verify tokens. This is sufficient for a single-service deployment (no separate verification service). RSA (`RS256`) would be required in a microservices architecture where multiple services verify tokens without access to the signing key — not applicable here.

The payload includes `sub` (subject/username), `scopes` (list of permitted scopes), `exp` (expiry timestamp), and `iat` (issued-at timestamp). This is a standard IETF JWT structure (RFC 7519).

**API Key Design (bcrypt hashed, prefix-indexed):**
API keys are generated as `ta_` + 32 URL-safe random bytes (from `secrets.token_urlsafe(32)`). Only the bcrypt hash is stored in the database — the plain key is shown once on creation and never stored or retrievable again. This is the standard design for API keys: even a full database dump cannot recover the plain keys.

**Prefix lookup optimization:**
Storing and indexing the first 12 characters of the key (`key_prefix`) allows the lookup query to use an index to narrow candidates before computing the expensive bcrypt verification. Without this, every authenticated API request would require a full table scan of `api_keys` followed by bcrypt verification on every row — O(n) both in SQL scans and cryptographic operations.

**Why bcrypt over SHA-256 for API key storage:**
SHA-256 is a fast hash. A GPU can compute billions of SHA-256 hashes per second, making offline brute-force attacks against a leaked hash database feasible. bcrypt is deliberately slow (a single bcrypt verification takes ~100ms). Combined with its built-in salt, this makes offline attacks computationally infeasible even with modern hardware.

**The `/auth/demo-token` endpoint:**
A no-credential endpoint issues a JWT for demonstrations, so a viewer can see the dashboard without the admin password. It is off by default and answers 404 unless `DEMO_LOGIN_ENABLED=true`. Its token has every scope except `admin`: a demo visitor can view data, load demo data, and change alert rules, clusters and labels, but cannot manage API keys or delete all data. It should stay off on any shared network.

---

## 13. Authorization — Scope-Based Access Control

### Decision: Three Scopes, No Roles

The system defines three permission scopes:

| Scope | Permitted Operations |
|-------|---------------------|
| `read:signals` | GET /signals, /mpi, /history, WebSocket /ws/heatmap |
| `read:segments` | GET /segments, /alerts, /playbooks |
| `write:alerts` | POST/DELETE /alerts, POST /playbooks, POST/DELETE /clusters |

**Why scopes over roles:**
RBAC (Role-Based Access Control) defines roles (e.g., `analyst`, `admin`) that bundle permissions. Scopes define permissions directly on tokens. In a system with two user classes (read-only analyst, full-access admin), scopes are equivalent to roles but simpler to implement. There is no need to maintain a role-permission mapping table.

**Why only three scopes:**
Over-segmenting permissions (e.g., separate scopes for `read:mpi` and `read:signals`) adds complexity without real security benefit when both resources are consumed by the same dashboard. Three scopes map cleanly to the three user categories that were anticipated: dashboard viewers, alert managers, and system administrators.

---

## 14. Rate Limiting — Fixed-Window Redis Algorithm

### Decision: Fixed-Window per IP per Minute, Redis-Backed, Graceful Degradation

**Algorithm:**

```
minute_bucket = floor(unix_timestamp / 60)
key           = "trend:rl:{client_ip}:{minute_bucket}"
count         = INCR(key)          # atomic; returns new count
if count == 1:
    EXPIRE(key, 120)               # TTL covers current + next window
if count > limit:
    return HTTP 429 Retry-After
```

**Why Redis over an in-process counter:**
An in-process counter (a Python dictionary keyed by IP) does not survive process restarts and does not share state across multiple API workers. Redis provides an atomic `INCR` operation that works correctly even when multiple workers handle requests from the same IP simultaneously.

**Why fixed-window over sliding-window:**
A sliding-window algorithm requires either a sorted set of timestamps (one Redis key per request) or an approximate sliding window using two fixed buckets. Both approaches are more complex. The fixed-window algorithm uses a single Redis key per IP per minute, which is memory-efficient and fast. The known weakness of fixed-window (a client can burst 2× the limit by sending requests at the end of one window and the start of the next) is acceptable for this system's threat model.

**Why separate limits for reads and writes:**
GET requests are cheap (simple SQL queries). POST/DELETE requests can trigger LLM calls, Kafka publishes, or bcrypt computations. Write operations are given a lower per-minute limit (`RATE_LIMIT_WRITE_PER_MINUTE=20` vs. `RATE_LIMIT_PER_MINUTE=60`) to prevent a single client from saturating the LLM API budget.

**TTL of 120 seconds:**
The key is set to expire 120 seconds after creation, which covers the current 60-second window plus the next. This prevents a race condition where a key is checked just before the window boundary and never cleaned up, leaving stale entries in Redis.

**Graceful degradation:**
If Redis is unavailable (network partition, Redis crash), the middleware logs a warning and passes the request through without rate limiting. The API remains available. Rate limiting is a quality-of-service feature, not a security boundary — if it becomes unavailable, the correct behavior is to degrade gracefully rather than take the API offline.

---

## 15. In-Memory Cache — Redis

### Decision: Redis 7 Alpine for Rate Limiting State

Redis serves a single role in this system: storing rate limit counters. It was not used for response caching, session storage, or as a Celery broker (the `CeleryExecutor` was not chosen for Airflow).

**Why Redis for rate limit state over Memcached:**
Redis supports atomic increment (`INCR`) and key expiration (`EXPIRE`) natively. Memcached supports neither natively — implementing a counter with TTL in Memcached requires a read-modify-write cycle, which is not atomic and creates race conditions under concurrent load.

**Non-standard port (6380):**
The Redis container binds to host port 6380 instead of the default 6379. This allows a developer with a locally installed Redis instance (on 6379) to run the project without a port conflict. Internally, within the Docker network, Redis still listens on 6379.

---

## 16. MPI Algorithm — Market Pressure Index

### Decision: Weighted Three-Component Score Capped at 1.0

The Market Pressure Index is the central quantitative output of the system. It measures how much "pressure" a topic cluster is generating in terms of volume, velocity, and sentiment.

**Formula:**

```
volume_score    = min((Σ source_weight[s] × signal_count[s]) / baseline_avg, 1)
velocity_score  = clamp((signals_last_15min / signals_prev_15min) − 1, 0, 1)
sentiment_score = positive_signals / all_signals

MPI = volume_score × 0.40 + velocity_score × 0.35 + sentiment_score × 0.25
```

**Component Weights (0.40 volume, 0.35 velocity, 0.25 sentiment):**
Volume reflects the scale of market activity, velocity whether it is accelerating, and sentiment its tone. Volume weighs most because one very positive tweet does not constitute market pressure; velocity comes next because the system looks for topics that are starting to rise. The weights are judgments, not fitted values, and live in `config/mpi_weights.json`.

**Known weakness:**
In simulations with no real trend, the MPI at 0.72 raised 20 to 37 false alerts per topic per day. A sequential detector (CUSUM) runs beside it in shadow mode and raised fewer than one. See the [thesis](thesis/Thesis.pdf), chapters 9 and 10.

**Source Weights (`config/source_weights.json`):**

| Source | Weight | Rationale |
|--------|--------|-----------|
| news | 1.2 | Authoritative, editorial review, corporate announcements |
| linkedin | 1.1 | Professional context, lower noise |
| reddit | 1.0 | Baseline; community sentiment, but includes speculation |
| twitter | 0.9 | High noise; includes memes, bots |
| scraper | 0.8 | Unverified sources, no editorial filter |
| rss | 0.7 | Often syndicated/republished content |

These weights are stored in an external JSON file (not hardcoded) so they can be updated by the weekly calibration DAG without a deployment.

**5-Minute Time Buckets:**
The heatmap X-axis is topic cluster, Y-axis is 5-minute time bucket. Each cell shows the MPI at the end of its bucket, computed by the same function that detection uses. This resolution provides enough granularity to distinguish a sudden 15-minute spike from a sustained hour-long trend, while remaining readable as a grid in the dashboard.

**Only `opportunity` and `threat` categories included:**
Signals classified as `noise` (irrelevant, off-topic, or ambiguous) are excluded from the MPI calculation. Including noise would dilute the volume score for high-signal clusters.

**Score cap at 1.0:**
Without a cap, volume spikes during major news events could produce MPI scores in the hundreds, making the color scale on the heatmap meaningless. Capping at 1.0 normalizes the score to a fixed range and makes the 0.72 golden record threshold a stable, interpretable boundary.

**Why `topic_tags[1]` (index 1, not index 0):**
PostgreSQL arrays are 1-indexed. `topic_tags[1]` retrieves the first element of the array. The signal producer stores the primary topic cluster at index 1, with additional contextual tags at higher indices. The MPI aggregation groups by `topic_tags[1]` to ensure each signal is attributed to exactly one primary cluster.

---

## 17. Signal Classification — Category and Sentiment

### Decision: LLM-Based Three-Class Classification over Keyword Rules

Each raw signal is classified into:
- **Category:** `opportunity` (positive development), `threat` (risk or negative development), or `noise` (irrelevant)
- **Sentiment:** `positive`, `negative`, or `neutral`
- **Urgency:** `high`, `medium`, or `low`
- **Confidence:** 0.0–1.0

**Why three categories for business signals, separate from sentiment:**
A signal can be `positive` in sentiment but `threat` in category. Example: a news article enthusiastically reporting that a competitor has secured a major contract is `positive` in sentiment but `threat` to our market position. Category and sentiment are orthogonal dimensions.

**Why LLM over a traditional classifier:**
- No labeled training data required.
- Context-aware: the same headline means different things depending on surrounding context.
- Generalizes to new topic clusters without retraining.
- Returns structured JSON output natively.

The trade-off is latency: a local model classified about 1,800 signals per hour in a small test. With Claude, the trade-off is also a fee per call. This is accepted because accurate classification is the core differentiator of the system.

---

## 18. Golden Record Generation Logic

### Decision: 0.72 MPI Threshold, Velocity-Based TTL, Audience Proxy as JSONB

**Why 0.72 as the default threshold:**
0.72 is an initial value chosen by judgment. It has not been calibrated with campaign results, because no campaign has been run. It is configurable via the `MPI_THRESHOLD` environment variable, and the weekly calibration DAG can propose updates once performance data exists.

**Why the TTL depends on velocity:**
Market pressure is transient. A topic cluster that was generating high MPI at 10:00 AM may have faded by 18:00. Golden records expire after 8 hours for the slowest topics and after 1 hour for the fastest, on the untested assumption that what rises quickly also fades quickly. This forces the system to revalidate that the signal is still strong before acting on it. The dashboard's segment sidebar only shows non-expired records.

**Why JSONB for `audience_proxy`:**
The audience proxy bundles targeting parameters (source distribution, topic tags, urgency level) into a single queryable field. The schema of these parameters may evolve — adding a new source type or a new urgency level should not require a schema migration. JSONB allows the structure to evolve while preserving query capability.

---

## 19. Performance Feedback Loop and Calibration

### Decision: Human-Approved Proposals, Not Auto-Applied Weights

The calibration system collects CTR and conversion data from ad platforms (Google Ads, Meta), runs a `ThresholdCalibrator` algorithm, and generates `calibration_proposals`. These proposals suggest new MPI threshold values and source weight distributions. They are **not auto-applied**.

**Why human approval:**
Automatically adjusting the MPI threshold based on 30 days of data could introduce a feedback loop where the system becomes over-fitted to recent market conditions. An abrupt market shift (a major regulatory announcement, a geopolitical event) would cause the calibration to produce a threshold that is meaningless outside that specific context. Human approval ensures that the proposed change is reviewed before affecting live campaigns.

**Atomic file write for `source_weights.json`:**
The weight update writes to a temporary file first, then replaces the target file using `tmp.replace(target_path)`. On POSIX systems, `os.replace()` is atomic at the filesystem level — either the old file or the new file is visible at any moment, never a partially-written file. This prevents the edge case where the application reads an incomplete config file during an update.

---

## 20. Alert Rules — Multi-Channel Notification

### Decision: Slack, Webhook, and SMTP, Credential Redaction in Responses

Alert rules define conditions (minimum MPI, minimum signal count, topic cluster pattern) and channels (where to send the notification when the condition is met). Credentials stored in the `channels` JSONB field are never returned by the API.

**Why credential redaction:**
The GET /alerts response removes `webhook_url`, `smtp_password`, `headers`, and `password` fields before returning data to the client. This is a defense-in-depth measure: even if an API key with `read:segments` scope is compromised, the attacker cannot extract Slack webhook URLs or SMTP passwords from the alerts listing. Credentials are write-once from the client's perspective.

**Why glob patterns for `topic_cluster`:**
A rule configured with `topic_cluster = "ai-*"` matches both `ai-chips` and `ai-regulation`. Without glob matching, an operator would need to create a separate alert rule for every cluster, multiplying maintenance burden. Python's `fnmatch` implements glob matching without a dependency.

**Suppression interval:**
The `suppression_minutes` field prevents the same alert rule from firing repeatedly in quick succession. Without it, a cluster that oscillates around the MPI threshold would generate alert floods. The suppression interval is per-rule, allowing high-urgency rules to suppress for only 5 minutes while lower-urgency rules suppress for 60.

---

## 21. Playbooks — Automated Action Chains

### Decision: JSON-Configured Action Chains with a Dry-Run Mode

Playbooks are YAML/JSON-configured automation sequences triggered by matching golden records. They chain actions like `bid_adjustment`, `content_brief`, and `slack_escalation` with configurable parameters.

**Why external JSON configuration, not code:**
Hardcoding playbook actions in Python requires a redeployment to change which actions fire for a given MPI threshold. Storing playbooks in `config/playbooks.json` allows a marketing operations team to modify automation rules without engineering involvement.

**Why dry-run mode:**
`POST /playbooks/test` executes the playbook against a synthetic golden record with `dry_run=True`, logging what would have happened without making real external API calls. This allows operators to validate new playbook configurations before they affect live campaigns. The dry-run result is stored in `playbook_runs` with `dry_run=True` for audit purposes.

---

## 22. WebSocket — Real-Time Heatmap Push

### Decision: Server-Initiated WebSocket Push Every 60 Seconds over Client-Side Polling

The MPI heatmap is delivered via a persistent WebSocket connection (`/ws/heatmap`), not via repeated HTTP GET requests.

**Why WebSocket over HTTP long-polling:**
HTTP long-polling holds a connection open waiting for a response, then immediately opens a new one. Each cycle involves full HTTP request/response headers. WebSocket establishes a single persistent connection with minimal framing overhead per message. For a 60-second push interval, the overhead difference is small, but WebSocket communicates intent clearly: the data is server-initiated, not client-triggered.

**Why JWT in query parameter, not Authorization header:**
The browser's native WebSocket API (`new WebSocket(url)`) does not support custom headers. The only mechanism for passing authentication credentials at connection time is via the URL query parameter or via the `Sec-WebSocket-Protocol` subprotocol field. The query parameter approach is simpler and requires no server-side parsing of subprotocol headers.

**Security note:** Passing JWTs in URLs means they appear in server access logs. This is mitigated by the 30-minute JWT expiry and the fact that the log files are not publicly accessible. For production systems that process regulated data, the subprotocol approach would be preferred.

**`asyncio.to_thread()` for `build_mpi_grid_dict()`:**
The MPI computation function is synchronous (it uses a psycopg2 connection from the thread-safe pool). Calling it directly from the async WebSocket handler would block the entire event loop, freezing all active WebSocket connections for the duration of the query. `asyncio.to_thread()` offloads the synchronous call to a thread pool, allowing the event loop to continue serving other connections.

**Close codes 4001 and 4003:**
WebSocket close codes in the 4000–4999 range are reserved for application-specific use. Code 4001 indicates an authentication failure (missing or invalid token), and 4003 indicates authorization failure (valid token, insufficient scope). The dashboard treats these codes as hard failures that force re-login rather than triggering the reconnect logic.

---

## 23. Dual Enrichment Mode — Batch vs. Streaming

### Decision: Airflow Batch as Default, Kafka Streaming as Optional Profile

The system supports two enrichment modes controlled by the `ENRICHMENT_MODE` environment variable.

**Batch mode (default, `ENRICHMENT_MODE=batch`):**
- Airflow DAG polls Kafka every 5 minutes.
- Signals are collected into a batch of up to 100 and sent to the LLM as a single API call.
- Latency: up to 5 minutes from raw signal to enriched signal.
- Cost: low (batching maximizes tokens per API call).

**Streaming mode (`ENRICHMENT_MODE=streaming`, activated via `--profile streaming`):**
- Three dedicated Docker services (`ClassifierStream`, `MPIStream`, `GoldenRecordStream`) run continuously.
- Signals are classified individually or in micro-batches as they arrive.
- Latency: under 30 seconds.
- Cost: higher (more API calls with less batching efficiency).

**Why batch as default:**
The 5-minute latency of batch mode is acceptable for most marketing intelligence use cases. Ad campaigns adjust bid strategies on hourly cycles; a 5-minute delay in detecting a trend does not meaningfully affect campaign performance. Batch mode is also simpler to operate — it requires no additional Docker services and fails gracefully when the LLM API is slow.

**Why streaming mode as an optional profile:**
Docker Compose profiles (`--profile streaming`) allow optional service groups to be activated selectively. This prevents the three streaming services from consuming CPU and memory when batch mode is sufficient. A user who needs sub-30-second latency (e.g., breaking news response) can opt in without any code changes.

---

## 24. Dashboard Frontend — React + Vite

### Decision: React 18 with Vite over Next.js, Create React App, or Vue

**Why React over Vue or Angular:**
React has the largest ecosystem and the most available reference implementations for the types of data visualization components used in this project (heat maps, gauges, time-series charts). The team's familiarity with React was also a factor.

**Why Vite over Create React App:**
Create React App uses Webpack under the hood. On a cold start, Webpack bundles the entire application before the dev server is available, taking 10–30 seconds. Vite uses native ES modules and pre-bundles only dependencies (not application code), making cold starts nearly instant. Hot module replacement in Vite is significantly faster.

**Why not Next.js:**
Next.js adds server-side rendering (SSR) and static site generation (SSG) capabilities that are not needed for this project. The dashboard is authenticated — there is no public-facing page that benefits from SSR. Server components and ISR (incremental static regeneration) add complexity without benefit. Vite + React is lighter and more appropriate for a pure single-page application.

**Why `node node_modules/vite/bin/vite.js` instead of `npm run dev`:**
The project directory path contains an ampersand (`Trend_Arbitrage_&_Zero-Day_Response`). When `npm run dev` is executed, npm invokes `vite` through `cmd.exe` on Windows, which interprets `&` as a command separator. The path is truncated, and Node.js looks for `vite.js` in the wrong directory. Invoking `node` with an explicit path bypasses `cmd.exe` entirely and correctly handles the special character.

**Vite Proxy Configuration:**
All API paths (`/auth`, `/signals`, `/mpi`, `/segments`, `/alerts`, `/clusters`, `/demo`, `/performance`, `/playbooks`, `/ws`) are proxied from the Vite dev server (port 3000) to the FastAPI server (port 8000). This allows the frontend to use relative paths (`fetch('/signals')`) without configuring CORS for local development. In production, this proxy is replaced by an Nginx reverse proxy that routes paths to the appropriate backend service.

---

## 25. Frontend State Management

### Decision: React Hooks + sessionStorage, No Redux or Zustand

**Why `sessionStorage` for the auth token:**
`sessionStorage` persists across page refreshes within the same browser tab but is cleared when the tab is closed. This is the correct security boundary for a JWT: the session ends when the user closes the browser. `localStorage` would persist the token indefinitely (survives browser restarts), which extends the exposure window if a token is leaked. `sessionStorage` is also tab-isolated, meaning a user with multiple dashboard tabs does not share a compromised token between them.

**Why no Redux or Zustand:**
This application has a single user (the admin). It does not have complex shared state between unrelated components, undo/redo requirements, or time-travel debugging needs. The heatmap data flows from the WebSocket to the `App` component and is passed down via props. The segments list flows from the REST poll to `App` and is passed down. `useState` + `useMemo` + `useCallback` covers all state requirements without the boilerplate overhead of a global state library.

**`useCallback` for `authFetch` and WebSocket connection:**
`authFetch` is memoized with `useCallback` because it is passed as a prop to child components. Without memoization, a new function reference is created on every render, causing every child component that receives `authFetch` as a prop to re-render unnecessarily.

**`useMemo` for KPI derivation:**
KPI values (total signals, peak MPI, active clusters, active segments) are derived from `heatmapData` and `segments`. `useMemo` recalculates these only when their input values change, preventing repeated array reductions on every render tick.

**WebSocket exponential backoff:**
The reconnection delay doubles on each failed attempt (2s → 4s → 8s → ... → 30s maximum). This prevents the client from hammering the API with reconnection attempts during a server outage. A fixed reconnect interval of 2 seconds would generate 30 connection attempts per minute per client; exponential backoff with a 30-second cap generates 2 per minute at steady state.

---

## 26. Demo Mode and Synthetic Data Seeding

### Decision: Password-Free JWT + API-Seeded Synthetic Data, No Hardcoded UI State

The demo mode allows a viewer to experience the full dashboard — with live data, WebSocket heatmap, and active segments — without knowing the admin password.

**Original design (broken):**
The initial implementation set `authToken = '__demo__'` and bypassed all authenticated API calls. The dashboard showed no data because the WebSocket required a valid JWT and `/segments` returned 401 without an Authorization header.

**Revised design:**
When `DEMO_LOGIN_ENABLED=true`, `GET /auth/demo-token` issues a real JWT with every scope except `admin`. The demo button appears only in that case, calls this endpoint and stores the returned token in sessionStorage. The session then works like any other, within those scopes. The first version was always on and granted every scope, so anyone who could reach the API had full access; this was corrected in December 2026.

**Why a server-issued token over a hardcoded fake token:**
A hardcoded fake token can be mistakenly reused. A server-issued token has a 30-minute expiry enforced by the JWT verification logic, and it can be revoked by rotating `API_SECRET_KEY`. The server also controls which scopes are granted to demo tokens, which is how the `admin` scope is withheld.

**Synthetic data seeding via `POST /demo/seed`:**
The seed endpoint generates configurable synthetic signals across all active topic clusters and inserts them into the real `enriched_signals` and `golden_records` tables. The heatmap and segments sidebar then show this data exactly as they would show real data — there is no special "demo data path" in the rendering code.

**Bias toward recent timestamps:**
One-third of seeded signals are given timestamps within the last 15 minutes (with random jitter). This ensures that the velocity component of the MPI score registers these signals as a recent spike, producing visually interesting heatmap cells rather than a flat historical line.

**`ON CONFLICT (event_id) DO NOTHING`:**
The seed endpoint generates a new `UUID` for each signal, so conflicts between separate seed runs are impossible. The `ON CONFLICT` clause is a defensive guard against the unlikely edge case where a UUID collision occurs (probability ≈ 1 in 10^36 per pair).

---

## 27. Signal Personalization — Cluster Configuration

### Decision: Self-Bootstrapping `cluster_configs` Table, Lazy Table Creation

The `PersonalizePage` allows users to define custom topic clusters. These are stored in a `cluster_configs` table and consumed by `POST /demo/seed` when generating synthetic data.

**Why a database table over a JSON config file:**
The five built-in clusters could have been stored in `config/clusters.json`. However, a database table supports atomic updates (edit one cluster without touching others), concurrent reads, and the full CRUD API without file I/O locking concerns. Most importantly, the table is editable from the UI without filesystem access.

**Why `CREATE TABLE IF NOT EXISTS` at runtime vs. a formal Alembic migration:**
This table was added during active development after the initial migration set was established. Adding a new Alembic migration requires the database to be running (for `alembic upgrade head` to succeed). The `ensure_table()` function in `clusters.py` creates the table lazily on the first API call if it does not exist, allowing the feature to work immediately after deployment without a separate migration step. For a production system with a formal CI/CD pipeline, this would be converted to an Alembic migration.

**Five built-in defaults (ai-chips, llm-regulation, generative-ai-tools, autonomous-vehicles, open-source-models):**
These clusters were selected because they represent distinct, high-signal areas of the AI/technology market in 2024–2025. Each cluster has materially different sentiment profiles (llm-regulation is predominantly negative/threat; generative-ai-tools is predominantly positive/opportunity), which produces a visually diverse and analytically meaningful demo heatmap.

**`POST /clusters/reset`:**
The reset endpoint deletes all custom configurations and restores the five defaults. This is essential for demo presentations: a presenter can always return to a known-good state with one API call rather than manually recreating five cluster records.

---

## 28. Infrastructure — Docker Compose

### Decision: All Infrastructure in Docker Compose, No Kubernetes

**Why Docker Compose over Kubernetes:**
Kubernetes is designed for operating distributed systems at scale — multiple nodes, automatic failover, horizontal pod autoscaling. This project runs on a single machine. Docker Compose provides service-level isolation, dependency ordering (`depends_on` + `healthcheck`), and a single `docker compose up -d` command to start the entire stack, without the overhead of a Kubernetes control plane, `kubectl` configuration, and Helm charts.

**Health checks on PostgreSQL and Redis:**
The Airflow services use `condition: service_healthy` in their `depends_on` blocks. Without health checks, Docker starts dependent services as soon as the container starts — but PostgreSQL takes several seconds to initialize after the container is running. A health check on `pg_isready` ensures Airflow does not attempt to connect before the database is accepting connections.

**Named volumes for persistent data:**
`postgres-data`, `redis-data`, and `airflow-logs` are Docker named volumes, not bind mounts. Named volumes survive container removal and are managed by Docker's storage driver. Bind mounts (paths like `./data:/var/lib/postgresql/data`) have correct semantics but create files owned by the container user, which can cause permission issues when accessed from the host on Linux.

---

## 29. Port Strategy

### Decision: Non-Standard Ports to Avoid Conflicts

| Service | Default Port | Project Port | Reason |
|---------|-------------|--------------|--------|
| PostgreSQL | 5432 | 5433 | Coexist with local Postgres installation |
| Redis | 6379 | 6380 | Coexist with local Redis installation |
| FastAPI | 8000 | 8000 | Standard FastAPI development port; kept |
| Vite | 5173 | 3000 | Industry convention for React dev servers |
| Airflow | 8080 | 8080 | Standard Airflow port; kept |

**Internal vs. external port distinction:**
Within the Docker Compose network, services communicate using their container names and default ports (`kafka:29092`, `postgres:5432`, `redis:6379`). The port offsets apply only to the host-to-container binding, so applications running on the host machine (like uvicorn, which connects via `localhost:5433`) use the offset ports. This separation means Docker service configurations do not need to change when offset ports are adjusted.

---

## 30. Launcher Script — demo.ps1

### Decision: PowerShell with EncodedCommand for Special Characters in Path

`demo.ps1` automates the full startup sequence: port cleanup, environment loading, Docker health checks, migrations, and spawning terminal windows for the API and frontend servers.

**Why port cleanup at the start:**
During development, servers crash, processes accumulate, and stale Python processes continue to occupy ports 8000 and 3000. Without proactive cleanup, attempting to start the API server fails silently (the new uvicorn process starts but the stale process holds the socket). Port cleanup at launch ensures a clean slate on every run.

**Why `Start-Process powershell.exe -WorkingDirectory` with `-EncodedCommand`:**
The project path contains `&` (`Trend_Arbitrage_&_Zero-Day_Response`). When PowerShell constructs a command string that includes this path, the `&` is interpreted as a call operator or command separator, breaking the path. Base64-encoding the command string via `-EncodedCommand` bypasses this entirely: the encoded bytes are passed as a single argument to PowerShell, decoded internally, and executed without re-parsing by the shell.

**Why `node .\node_modules\vite\bin\vite.js` instead of `npm run dev`:**
This is the same issue as described in Section 24. `npm run dev` spawns `cmd.exe` to invoke the Vite binary, and `cmd.exe` truncates the path at the `&`. Calling `node` with an explicit path to the Vite binary avoids `cmd.exe` entirely.

---

## 31. Configuration Files — External JSON

### Decision: `config/source_weights.json` and `config/playbooks.json` as Hot-Reloadable Config

Both the source weight configuration and the playbook definitions are stored as external JSON files rather than environment variables or database tables.

**Why not environment variables:**
Environment variables are strings. A source weights configuration is a JSON object with six numeric values. Encoding it as a single environment variable string requires escaping and parsing logic on every read. Environment variables also cannot be updated without restarting the process.

**Why not a database table:**
Source weights are a global configuration (one set per deployment), not per-entity data (like cluster configs, which are per-cluster). A database table is appropriate for per-entity data with CRUD semantics. A config file is appropriate for a single, globally-applicable configuration that changes infrequently and is applied once per computation cycle.

**Hot reloading:**
The MPI aggregator and playbook engine read these files at the start of each computation cycle (every 5 minutes in Airflow mode). Configuration changes take effect on the next cycle without restarting any service.

**`_comment` keys preserved on update:**
The `POST /performance/apply-proposal` endpoint rewrites `source_weights.json` but explicitly preserves any key beginning with `_` (by convention, JSON comments). This allows the config file to contain human-readable documentation of what each weight means, without that documentation being destroyed by automated updates.

---

## 32. Error Handling Strategy

### Decision: Redact Internal Errors at the API Boundary

The generic exception handler in `api/main.py` catches all unhandled exceptions and returns:

```json
{"detail": "Internal server error"}
```

The actual exception, including stack traces, PostgreSQL connection strings (DSNs), API keys, and internal module paths, is logged server-side but never included in the HTTP response.

**Why this matters:**
A stack trace in a production API response exposes internal module paths, library versions, and SQL query fragments. An attacker can use this information to identify vulnerable library versions or infer database schema from SQL error messages. Returning a generic message to the client while logging the full error server-side provides the debugging information developers need without the exposure.

**422 validation errors (Pydantic):**
FastAPI automatically returns 422 Unprocessable Entity for request bodies that fail Pydantic validation (e.g., a `positive_ratio` outside [0, 1]). These errors include field names and validation messages, which is intentional — they are user-facing guidance, not internal errors.

---

## 33. Security Decisions

### Summary of Security Design Choices

| Decision | Mechanism | Reason |
|----------|-----------|--------|
| Passwords never stored | bcrypt hash only | Stolen database cannot recover credentials |
| JWTs short-lived | 30-minute expiry | Limits damage from token leakage |
| API keys prefix-indexed | key_prefix column | Fast lookup without full table scan |
| Credentials never returned | Redaction in GET /alerts | Defense-in-depth against scope escalation |
| Error details redacted | Generic 500 response | Prevents information leakage |
| Session tokens in sessionStorage | Not localStorage | Cleared on tab close; tab-isolated |
| WebSocket JWT in query param | Browser API limitation | Mitigated by short expiry |
| CORS `allow_origins=["*"]` | Development setting | Must be restricted in production |
| Demo login | Off by default; no `admin` scope | Keep it off on shared networks |

---

## 34. Decisions Not Made — Deliberate Omissions

**No rate limiting on `/auth/demo-token`:**
This endpoint has no rate limit, but it is off by default. When switched on, it is used in demo contexts where the API is started fresh and rate limit state in Redis is empty. Adding rate limiting here would require Redis to be running, creating a hard dependency that breaks the demo flow when Redis is temporarily unavailable.

**No soft delete on `enriched_signals`:**
Signals are physically deleted by `DELETE /demo/reset`, which requires the `admin` scope. The audit trail for signals is maintained by the `mpi_history` table (which archives MPI scores) and Kafka (which retains raw events for 168 hours). Physical deletion keeps the `enriched_signals` table small and queries fast.

**No API versioning:**
Discussed in Section 11. Appropriate for a single-client system; would be required before exposing the API to third-party consumers.

**No prompt caching:**
When Claude is configured, prompt caching could reduce token costs for the repeated system prompt. It is not needed with the default local models, which have no fee per token.

**No TLS in development:**
All services communicate over plain HTTP within the Docker network. TLS between internal services adds certificate management overhead that is not justified in a development environment. In production, TLS is terminated at the load balancer / reverse proxy layer (e.g., Nginx with Let's Encrypt certificates), and internal service communication can remain plain HTTP within a private network.

---

## 35. Summary Trade-Off Table

| Decision | Chosen | Alternative | Reason for Choice |
|----------|--------|-------------|-------------------|
| Message broker | Kafka | RabbitMQ | Durable log, replay, fan-out |
| Orchestrator | Airflow | Prefect | Industry standard, portfolio value |
| LLM | Local Qwen + Gemma (Claude optional) | Claude API only | No fee per call; text stays on the machine |
| Database | PostgreSQL 16 | MySQL, MongoDB | JSONB, arrays, MVCC, extensions |
| API framework | FastAPI | Flask, Django | Async, Pydantic validation, OpenAPI |
| Auth tokens | JWT (HS256) | Session cookies | Stateless, scalable, standard |
| API key storage | bcrypt hash | SHA-256 | GPU-resistant, salted |
| Rate limiting | Fixed-window | Sliding-window | Simpler, memory-efficient |
| MPI weights | 0.40 volume / 0.35 velocity / 0.25 sentiment | Equal weighting | Volume is primary pressure indicator |
| Frontend | React + Vite | Next.js, Vue | SPA is sufficient; Vite speed |
| State management | React hooks | Redux, Zustand | Single-user app; minimal state |
| Token storage | sessionStorage | localStorage | Expires on tab close |
| Realtime | WebSocket | Long-polling | Server-initiated, persistent |
| Enrichment default | Airflow batch | Always streaming | Cost and simplicity |
| Schema migrations | Alembic | Raw SQL | Version-controlled, reversible |
| Connection pool | ThreadedConnectionPool | AsyncConnectionPool | Sync endpoints in thread pool |
| Container runtime | Docker Compose | Kubernetes | Single-node; no orchestration needed |
| Config format | External JSON | Env vars, DB table | Hot-reloadable, human-readable |

---

*Every decision in this document is reflected in the source code. The architecture is designed to be incrementally production-hardened: swapping `LocalExecutor` for `CeleryExecutor`, enabling the rate limiter after the ASGI rewrite, adding TLS termination, and restricting CORS are all isolated changes that do not require redesigning any layer of the system.*
