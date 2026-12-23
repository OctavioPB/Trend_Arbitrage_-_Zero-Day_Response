# Setup and configuration

> Technical reference for [Trend Arbitrage & Zero-Day Response](../README.md).

## Setup

### Prerequisites

- Docker Desktop ≥ 4.x with Docker Compose v2
- Python 3.11+
- [Ollama](https://ollama.com) running on your machine, for the default local models:
  `ollama pull qwen3:4b-instruct-2507-q4_K_M`, `ollama pull gemma4:26b-a4b-it-qat`, `ollama pull bge-m3`.
  To use Claude instead, set `LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY`

### Quickstart

```powershell
# 1. Clone and configure
git clone https://github.com/OctavioPB/Trend_Arbitrage_-_Zero-Day_Response.git
cd Trend_Arbitrage_-_Zero-Day_Response
cp .env.example .env
# Edit .env — at minimum set API_SECRET_KEY and API_ADMIN_PASSWORD

# 2. Start infrastructure (Kafka, Postgres, Redis, Airflow)
docker-compose up -d

# 3. Initialize the Airflow metadata database (run once after first `up`)
#    airflow-init can fail silently on first boot due to a network race condition;
#    running it explicitly guarantees the DB is migrated before the webserver starts.
docker-compose run --rm airflow-init

# 4. Apply project DB migrations (trend_arbitrage schema)
pip install alembic psycopg2-binary python-dotenv
$env:POSTGRES_DSN="postgresql://trend:trend@localhost:5433/trend_arbitrage"
alembic upgrade head

# 5. Verify services
docker-compose ps                        # all containers should be healthy
curl http://localhost:8080/health        # Airflow webserver → {"status":"healthy"}
```

> **Port offsets:** this project uses non-default host ports to coexist with other
> Docker projects. PostgreSQL is exposed on **5433** (not 5432) and Redis on **6380**
> (not 6379). Internal Docker networking still uses the standard ports — only host
> access differs. Keep the `localhost` addresses in `.env`; containers get their own.

### Activate streaming mode (optional, recommended for sub-30 s latency)

```bash
# In .env
ENRICHMENT_MODE=streaming

# Build and start streaming services alongside the base stack
docker-compose --profile streaming up -d

# Streaming services started:
#   trend_streaming_classifier    — raw_signals → enriched_signals (< 30 s)
#   trend_streaming_mpi           — enriched_signals → mpi_update (in-memory)
#   trend_streaming_golden_record — mpi_update → golden_record_ready
```

### Start the API and dashboard (development)

```powershell
# ── API ──────────────────────────────────────────────────────────────────────
pip install -r requirements.txt

# Load .env before starting uvicorn so API_ADMIN_PASSWORD and other vars are set.
# PowerShell one-liner — run from the repo root:
Get-Content .env | Where-Object { $_ -match '^\w' } | ForEach-Object { $k,$v = $_ -split '=',2; [System.Environment]::SetEnvironmentVariable($k, $v) }
uvicorn api.main:app --reload --port 8000

# ── Dashboard ─────────────────────────────────────────────────────────────────
# Use 'node ... vite.js' directly — npm/npx both spawn cmd.exe internally,
# which interprets the '&' in the repo folder name as a command separator
# and truncates the module path.
cd dashboard
npm install
node node_modules/vite/bin/vite.js
# → http://localhost:3000
```

> **Login credentials:** use the values of `API_ADMIN_USER` and `API_ADMIN_PASSWORD`
> from your `.env` file. The API returns `503` if `API_ADMIN_PASSWORD` is not set —
> confirm the env-loading step ran before starting uvicorn.

## Service URLs

| Service | URL | Credentials |
|---|---|---|
| Airflow UI | http://localhost:8080 | admin / admin |
| FastAPI docs | http://localhost:8000/docs | — (JWT required for protected routes) |
| React dashboard | http://localhost:3000 | API_ADMIN_USER / API_ADMIN_PASSWORD (from .env) |
| PostgreSQL | localhost:**5433** | trend / trend · db: trend_arbitrage |
| Kafka | localhost:9092 | — |
| Redis | localhost:**6380** | — |

### API authentication

```bash
# Get a JWT token
curl -X POST http://localhost:8000/auth/token \
  -d "username=admin&password=<API_ADMIN_PASSWORD>" \
  -H "Content-Type: application/x-www-form-urlencoded"

# Use the token
curl http://localhost:8000/mpi \
  -H "Authorization: Bearer <token>"
```

`DEMO_LOGIN_ENABLED=true` adds a "Preview Demo" button that signs in without a password. Demo visitors can view everything and load demo data, but cannot manage API keys or clear the database. It is off by default; do not use it on a shared network.

Managing API keys and `DELETE /demo/reset` need the `admin` scope, which the admin login has. API keys created earlier do not have it.

## Configuration Without Code Deploy

These files are reloaded at runtime — edit and save; no restart required unless noted.

| File | Controls | Restart? |
|---|---|---|
| `config/mpi_weights.json` | Volume / velocity / sentiment weights in MPI formula | No |
| `config/source_weights.json` | Per-source signal multipliers (reddit, twitter, news…) | No |
| `config/audience_mapping.json` | Cluster → ad audience targeting attributes | No |
| `config/playbooks.json` | Playbook definitions, action chains, dry-run flag | No |
| `config/rss_feeds.json` | RSS/Atom feeds polled by the RSS producer | Producer restart |
| `config/streaming.json` | Micro-batch size, evaluation interval, cooldown | Streaming restart |
| `config/detector.json` | Surge detector sensitivity | No |
| `config/company_profile.json` | Product description used to score relevance | No |
| `.env` (`DETECTOR`) | Which detector may alert: `mpi` or `cusum` | Process restart |
| `.env` (`CLUSTERING_MODE`) | Group topics by `tags` or `semantic` meaning | Process restart |
| `.env` (`PLAYBOOKS_DRY_RUN`) | `true` simulates playbooks, `false` lets them act | Process restart |
| `.env` (`MPI_THRESHOLD`) | Golden Record trigger threshold | Process restart |
| `.env` (`ENRICHMENT_MODE`) | Switch batch ↔ streaming | Full service restart |

**Calibration proposals** (F7) can auto-update `source_weights.json` via `POST /performance/apply-proposal/{id}` — write is atomic (temp file + rename). `MPI_THRESHOLD` changes are returned as a note in the API response for manual `.env` update.

## Database Migrations

```bash
# Apply all pending migrations
alembic upgrade head

# Generate a new migration after model changes
alembic revision --autogenerate -m "add foo column"

# Roll back one step
alembic downgrade -1

# Check current revision
alembic current
```
