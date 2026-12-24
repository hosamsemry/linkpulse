# LinkPulse

[![CI](https://github.com/hosamsemry/linkpulse/actions/workflows/ci.yml/badge.svg)](https://github.com/hosamsemry/linkpulse/actions/workflows/ci.yml)

A production-oriented **URL Shortener & Click Analytics** service built with **FastAPI**, **PostgreSQL**, and **Redis** (with automatic in-memory TTL fallback) — designed around real-world **CI/CD**, **cloud deployment**, and **observability**.

## Architecture

```mermaid
flowchart LR
    Client["Browser / Mobile / API"] --> App["FastAPI App\n(Built-in UI + REST API)"]
    App -->|Cache-Aside + Rate Limit| Cache["Redis\n(or In-Memory TTL fallback)"]
    App -->|Links & Async Click Events| DB["PostgreSQL\n(Alembic Migrations)"]
    App -->|/metrics| Prom["Prometheus"]
    Prom --> Grafana["Grafana Dashboard"]
    App -->|Errors & Traces| Sentry["Sentry"]
```

## Key Features

- **Fast Redirects with Cache-Aside**: `GET /{code}` checks Redis (or in-memory TTL cache) first, returns `302 Found` with `X-Cache: HIT|MISS`, and persists click analytics asynchronously in a background task.
- **Built-in Responsive UI**: Self-contained HTML/CSS/JS dashboard at `/` with KPI summary, custom aliases, optional link expiration, mobile-safe clipboard copy, and referrer analytics.
- **Production Hardening**:
  - Per-IP write rate limiting (`429 Too Many Requests` + `Retry-After`) backed by Redis or in-memory fallback.
  - Self-redirect loop & private/loopback/SSRF target URL blocking (`422`).
  - Serverless Postgres pool tuning (`pool_recycle`, `pool_pre_ping`, connect timeouts) and fail-fast `/ready` probes.
  - Security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`) and structured JSON `500` error responses correlated by `X-Request-ID`.
- **Observability Out of the Box**:
  - Structured JSON logs (`structlog`) with `request_id` correlation across logs, responses, and Sentry tags.
  - Prometheus `/metrics` (optional Bearer token auth) with HTTP histograms + custom business counters (`linkpulse_links_created_total`, `linkpulse_redirects_total`, `linkpulse_cache_lookups_total`, `linkpulse_rate_limited_total`).
  - Pre-provisioned Grafana dashboard (`LinkPulse — Service & Business Overview`).
  - Privacy-aware analytics (visitor IPs are hashed with salted SHA-256).

## Stack

- **Backend & UI**: Python 3.12, FastAPI, SQLAlchemy 2 (async), `asyncpg`, Alembic, Jinja2, `uv`
- **Storage & Caching**: PostgreSQL 16, Redis 7 (with `cachetools.TTLCache` fallback)
- **Observability**: `structlog`, Prometheus, Grafana, Sentry SDK
- **CI/CD & Cloud**: GitHub Actions, GHCR, Render, Neon PostgreSQL

---

## Quickstart (Docker Compose)

Starts the full stack: **FastAPI app**, **PostgreSQL**, **Redis**, **Prometheus**, and **Grafana**.

```bash
# Build and start all services (runs Alembic migrations automatically)
docker compose up -d --build

# Check container status
docker compose ps

# Follow structured JSON app logs
docker compose logs -f app

# Stop containers (preserves Postgres & Grafana data volumes)
docker compose down

# Stop containers and wipe all local data volumes
docker compose down -v
```

### Access on Local Network / Mobile

Pass your machine's LAN IP via `BASE_URL` so shortened links work directly from other devices on the same Wi-Fi:

```bash
BASE_URL=http://<YOUR_LAN_IP>:8000 docker compose up -d
```

### Local Service URLs

| Service | URL | Notes |
| :--- | :--- | :--- |
| **App UI** | http://localhost:8000 | Built-in web interface |
| **OpenAPI Docs** | http://localhost:8000/docs | Interactive Swagger UI |
| **Health / Ready** | http://localhost:8000/health · `/ready` | Liveness & DB/cache readiness probes |
| **Raw Metrics** | http://localhost:8000/metrics | Prometheus exposition format |
| **Prometheus** | http://localhost:9090 | Scrape targets & PromQL explorer |
| **Grafana** | http://localhost:3000 | Pre-loaded overview dashboard (no login required locally) |

> Host ports for Postgres (`15432`) and Redis (`16379`) are mapped away from default ports (`5432`/`6379`) to avoid colliding with local system services. Override via `POSTGRES_HOST_PORT` / `REDIS_HOST_PORT`.

---

## Local Development (Without Docker for the App)

Requires Python 3.12 and [`uv`](https://docs.astral.sh/uv/).

```bash
# Install runtime + dev dependencies
uv sync

# Copy example environment config
cp .env.example .env

# Start only Postgres and Redis via Docker
docker compose up -d postgres redis

# Apply database migrations
uv run alembic upgrade head

# Run FastAPI with hot reload
uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### Database Migrations (Alembic)

```bash
# Upgrade to latest migration
uv run alembic upgrade head

# Create a new migration after editing app/models.py
uv run alembic revision --autogenerate -m "describe change"

# Roll back one migration
uv run alembic downgrade -1
```

---

## Testing & Code Quality

```bash
# Lint & formatting checks
uv run ruff check .
uv run ruff format --check .

# Auto-fix lint / format issues
uv run ruff check --fix .
uv run ruff format .

# Fast unit & API test suite (SQLite + in-memory cache)
uv run pytest -v

# Full integration test suite against live Docker Postgres & Redis
TEST_DATABASE_URL="postgresql+asyncpg://linkpulse:linkpulse@localhost:15432/linkpulse" \
TEST_REDIS_URL="redis://localhost:16379/1" \
uv run pytest -v
```

---

## Traffic Generation & PromQL Queries

Generate realistic traffic (link creation, cached redirects, stats lookups, and occasional `404`s) to populate Grafana and Prometheus:

```bash
uv run python scripts/load_test.py --base-url http://localhost:8000 --duration 30 --concurrency 4
```

Useful PromQL queries to run at http://localhost:9090:

```promql
# Requests/sec by HTTP status code
sum by (status) (rate(http_requests_total[1m]))

# p95 HTTP request latency (seconds)
histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket[1m])))

# Redis cache hit ratio (0..1)
sum(rate(linkpulse_cache_lookups_total{result="hit"}[5m]))
/
clamp_min(sum(rate(linkpulse_cache_lookups_total[5m])), 1e-9)

# Redirects/sec by outcome (ok, not_found, expired)
sum by (outcome) (rate(linkpulse_redirects_total[1m]))
```

---

## API Reference

| Method & Path | Description |
| :--- | :--- |
| `GET /` | Built-in HTML UI |
| `POST /api/links` | Create a short link (`url`, optional `custom_code`, optional `expires_in_hours`) |
| `GET /api/links?limit=20` | List recent active links with total click counts |
| `GET /api/links/{code}/stats` | Click analytics (total, last 24h, top referrers, recent clicks) |
| `DELETE /api/links/{code}` | Delete link (cascades click events & evicts cache) |
| `GET /{code}` | `302` redirect to destination URL (`X-Cache: HIT\|MISS`, `410` if expired) |
| `GET /health` | Liveness probe (`status`, `version`, `environment`) |
| `GET /ready` | Readiness probe (verifies Postgres & cache with 2s timeout) |
| `GET /metrics` | Prometheus metrics (requires `Authorization: Bearer <METRICS_TOKEN>` if set) |

---

## Configuration (Environment Variables)

See [.env.example](.env.example) for defaults:

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `APP_ENV` | `development` | Environment tag (`development`, `test`, `production`) |
| `APP_VERSION` | `dev` | Release/git SHA exposed via `/health` and Sentry |
| `BASE_URL` | `http://localhost:8000` | Public base URL used for generated short links & loop checks |
| `DATABASE_URL` | `postgresql+asyncpg://...` | Async Postgres URL (auto-normalizes `postgres://` & `sslmode`) |
| `REDIS_URL` | *(empty)* | Redis URL; falls back to in-memory TTL cache when unset |
| `CACHE_TTL_SECONDS` | `300` | Max redirect cache TTL in seconds |
| `IP_HASH_SALT` | `linkpulse-dev-salt` | Salt for SHA-256 IP hashing (set a strong secret in prod) |
| `LOG_LEVEL` / `LOG_FORMAT` | `INFO` / `json` | Logging verbosity and output format (`json` or `console`) |
| `SENTRY_DSN` | *(empty)* | Enables Sentry error & performance tracking when set |
| `METRICS_TOKEN` | *(empty)* | Optional Bearer token required to access `/metrics` |
| `RATE_LIMIT_ENABLED` | `true` | Enable per-IP write rate limiting |
| `RATE_LIMIT_WRITE_MAX` | `30` | Max write requests per IP per window |
| `RATE_LIMIT_WINDOW_SECONDS` | `60` | Rate limit window duration in seconds |
| `ALLOW_PRIVATE_URLS` | `false` | Block private/localhost/SSRF target URLs when `false` |
| `ENABLE_DEBUG_ENDPOINTS` | `false` | Mounts `POST /api/debug/error` for incident drills when `true` |

---

## CI/CD Pipeline

Every pull request and push to `main` runs [.github/workflows/ci.yml](.github/workflows/ci.yml):

1. **Lint & Format** — `ruff check .` and `ruff format --check .`
2. **Tests & Migrations** — runs `alembic upgrade head` against a Postgres 16 service container, then runs `pytest` in both SQLite/in-memory mode and live Postgres 16 + Redis 7 integration mode
3. **Security Audit** — exports frozen runtime dependencies and audits them with `pip-audit`
4. **Docker Build, Smoke Test & GHCR Publish** — builds the multi-stage image with `APP_VERSION=<git-sha>`, boots the container to verify `/health` returns the expected SHA, and (on `main`) publishes tagged images (`:latest`, `:sha-<short>`, `:<full-sha>`) to `ghcr.io/hosamsemry/linkpulse`

Weekly automated dependency updates for `uv`, `github-actions`, and `docker` are configured in [.github/dependabot.yml](.github/dependabot.yml).

---

## Roadmap

- [x] **Phase 0** — Repository setup
- [x] **Phase 1** — Core FastAPI app, database migrations, hybrid cache, built-in HTML UI, tests & Docker
- [x] **Phase 2** — Structured logging, `/health` & `/ready`, Prometheus + Grafana local stack, Sentry SDK & production hardening
- [x] **Phase 3** — GitHub Actions CI (`ruff`, `pytest` w/ Postgres & Redis, `pip-audit`, container smoke test & GHCR publishing)
- [ ] **Phase 4** — Live Render deployment, Neon Postgres, CD pipeline, Sentry releases & Grafana Cloud alerts
- [ ] **Phase 5** — Incident drill, rollback runbook & final documentation
