<p align="center">
  <img src="app/static/logo.svg" alt="LinkPulse Logo" width="72" height="72" />
</p>

<h1 align="center">LinkPulse</h1>

<p align="center">
  Production-oriented <strong>URL Shortener &amp; Click Analytics</strong> service built with FastAPI, PostgreSQL, Redis, GitHub Actions CI/CD, Render, Neon, Sentry, and Prometheus + Grafana.
</p>

<p align="center">
  <a href="https://github.com/hosamsemry/linkpulse/actions/workflows/ci.yml"><img src="https://github.com/hosamsemry/linkpulse/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <a href="https://github.com/hosamsemry/linkpulse/actions/workflows/cd.yml"><img src="https://github.com/hosamsemry/linkpulse/actions/workflows/cd.yml/badge.svg" alt="CD" /></a>
  <a href="https://linkpulse-latest.onrender.com/"><img src="https://img.shields.io/badge/Live%20Demo-Render-38bdf8?style=flat" alt="Live Demo" /></a>
</p>

**Live App**: https://linkpulse-latest.onrender.com/ *(Render free tier — first request after idle may take ~30s to wake)*

---

## Production Architecture

```mermaid
flowchart LR
    Dev["Push / PR to GitHub"] --> CI["GitHub Actions CI\n(Ruff · Pytest w/ PG+Redis · pip-audit · Docker Smoke)"]
    CI -->|main push| GHCR["GHCR\nghcr.io/hosamsemry/linkpulse:<sha>"]
    GHCR -->|workflow_run| CD["GitHub Actions CD\n(Alembic Migrate -> Render Deploy -> Smoke Test)"]
    CD --> Render["Render Web Service\n(FastAPI + Built-in UI)"]
    Render -->|Links, Users & Clicks| Neon["Neon PostgreSQL"]
    Render -->|Cache-Aside & Rate Limit| Cache["Redis / In-Memory TTL"]
    Render -->|Errors & Traces| Sentry["Sentry"]
    Grafana["Grafana Cloud\n(Dashboard & Alerts)"] -->|Bearer /metrics scrape| Render
```

## Key Features

- **Fast Redirects with Cache-Aside**: `GET /{code}` checks Redis (or in-memory TTL fallback) first, returns `302 Found` with `X-Cache: HIT|MISS`, and persists click analytics asynchronously in a background task.
- **Hybrid Authentication & Link Ownership**:
  - Argon2id password hashing (`argon2-cffi`) + HS256 JWT (`pyjwt`) via `HttpOnly`/`SameSite=Lax` cookies (UI) and `Authorization: Bearer` headers (API).
  - Anonymous visitors can shorten and test public links; signed-in users get a private workspace where only the owner can view analytics or delete their links.
- **Built-in Responsive UI**: Self-contained HTML/CSS/JS app with custom vector SVG logo & favicon, auth modal, KPI strip, referrer breakdown bars, mobile-safe clipboard fallback, and production-hidden dev footer links.
- **Production Hardening**:
  - Per-IP rate limiting on write (`30/min`) and auth (`10/min`) endpoints (`429` + `Retry-After`) backed by Redis or in-memory fallback (fails open on Redis blips).
  - Self-redirect loop & private/loopback/SSRF target URL blocking (`422`).
  - Serverless Postgres pool tuning (`pool_recycle`, `pool_pre_ping`, connect timeouts) and fail-fast `/ready` probes (`2s` timeout).
  - Security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`), `Cache-Control: no-store` on private/auth endpoints, and structured JSON `500` error responses correlated by `X-Request-ID`.
- **End-to-End Observability**:
  - Structured JSON logs (`structlog`) with `request_id` propagated across HTTP responses, logs, and Sentry tags.
  - Prometheus `/metrics` (Bearer-protected in prod) with HTTP latency histograms + custom business counters (`linkpulse_links_created_total`, `linkpulse_redirects_total`, `linkpulse_cache_lookups_total`, `linkpulse_rate_limited_total`, `linkpulse_auth_events_total`).
  - Pre-built 8-panel Grafana dashboard ([linkpulse-overview.json](infra/grafana/dashboards/linkpulse-overview.json)) for both local Docker Grafana and Grafana Cloud.
  - Privacy-first analytics (visitor IPs hashed with salted SHA-256).

## Stack

- **Backend & UI**: Python 3.12, FastAPI, SQLAlchemy 2 (async), `asyncpg`, Alembic, Jinja2, Argon2, PyJWT, `uv`
- **Storage & Caching**: PostgreSQL 16 (Neon in prod), Redis 7 (with `cachetools.TTLCache` fallback)
- **Observability**: `structlog`, Prometheus, Grafana / Grafana Cloud, Sentry SDK
- **CI/CD & Cloud**: GitHub Actions, GHCR, Render, Dependabot

---

## CI/CD Pipeline

### Continuous Integration — [.github/workflows/ci.yml](.github/workflows/ci.yml)
Runs on every PR and push to `main`:
1. **Lint & Format** — `ruff check .` and `ruff format --check .`
2. **Tests & Migrations** — runs `alembic upgrade head` against a Postgres 16 service container, then executes `pytest` in both SQLite/in-memory mode and live Postgres 16 + Redis 7 integration mode
3. **Dependency Security Audit** — exports frozen runtime requirements and scans with `pip-audit`
4. **Docker Build, Smoke Test & GHCR Publish** — builds the multi-stage image with `APP_VERSION=<git-sha>`, boots the container to verify `/health` reports the exact SHA, and (on `main` only) publishes `:latest`, `:sha-<short>`, and `:<full-sha>` to `ghcr.io/hosamsemry/linkpulse`

### Continuous Deployment — [.github/workflows/cd.yml](.github/workflows/cd.yml)
Triggers automatically when **CI** succeeds on `main` (or manually via `workflow_dispatch`):
1. Runs `alembic upgrade head` against production **Neon** PostgreSQL
2. Triggers Render's Deploy Hook with the URL-encoded immutable GHCR image tag (`ghcr.io/hosamsemry/linkpulse:<sha>`)
3. Polls `/health` until the live service serves `version == <sha>`, then verifies `/ready` returns `200`
4. Optionally notifies **Sentry** of release `linkpulse@<sha>`

Weekly grouped dependency updates for `uv`, `github-actions`, and `docker` are managed by [.github/dependabot.yml](.github/dependabot.yml).

---

## Incident Response & Rollback Runbook

### 1. Detecting & Triaging an Incident
1. **Alert fires** in Grafana Cloud (e.g., `5xx Error Rate > 0` or `up == 0`) or a new issue appears in **Sentry**.
2. Grab the **`request_id`** from the client's JSON `500` response (`X-Request-ID` header / body) or the Sentry tag `request_id`.
3. Filter Render structured JSON logs by `request_id` to trace the exact request path, status code, and latency.
4. Check `/health` (confirms exact deployed commit SHA) and `/ready` (isolates Neon DB vs cache issues).

### 2. Controlled Incident Drill (Verification)
To test end-to-end error tracking and alerting on demand:
1. Temporarily set `ENABLE_DEBUG_ENDPOINTS=true` in Render's Environment settings.
2. Trigger a controlled 500 with a traceable request ID:
   ```bash
   curl -i -X POST https://linkpulse-latest.onrender.com/api/debug/error \
     -H "X-Request-ID: drill-001"
   ```
3. Verify: JSON `500` response with `"request_id": "drill-001"` → matching Render JSON log → Sentry issue tagged `request_id: drill-001` → Grafana Cloud 5xx chart / alert.
4. Set `ENABLE_DEBUG_ENDPOINTS=false` immediately afterward.

### 3. One-Click Rollback to a Previous Immutable Image
Every commit on `main` publishes an immutable image tag `ghcr.io/hosamsemry/linkpulse:<full-sha>`. To roll back without reverting git history:

```bash
# Find the last known-good commit SHA
git log --oneline -n 5

# Trigger CD to redeploy that exact previous image (skipping migrations)
gh workflow run cd.yml \
  -f image_tag="<PREVIOUS_FULL_40_CHAR_SHA>" \
  -f run_migrations=false
```

*(Or run **Actions → CD → Run workflow** in the GitHub UI with `image_tag` and `run_migrations=false`.)*
CD will deploy the previous image to Render and automatically confirm `/health` reports `<PREVIOUS_FULL_40_CHAR_SHA>` and `/ready` returns `200`.

---

## Quickstart (Local Docker Compose)

Starts the full local stack: **FastAPI app**, **PostgreSQL 16**, **Redis 7**, **Prometheus**, and **Grafana**.

```bash
# Build and start all services (runs Alembic migrations automatically)
docker compose up -d --build

# Follow structured JSON app logs
docker compose logs -f app

# Stop containers (preserves local data volumes)
docker compose down

# Access from mobile on the same Wi-Fi
BASE_URL=http://<YOUR_LAN_IP>:8000 docker compose up -d
```

| Service | Local URL | Notes |
| :--- | :--- | :--- |
| **App UI** | http://localhost:8000 | Built-in web interface |
| **OpenAPI Docs** | http://localhost:8000/docs | Interactive Swagger UI |
| **Health / Ready / Metrics** | http://localhost:8000/health · `/ready` · `/metrics` | Probes & Prometheus metrics |
| **Prometheus** | http://localhost:9090 | Scrape targets & PromQL explorer |
| **Grafana** | http://localhost:3000 | Pre-loaded overview dashboard |

> Host ports for Postgres (`15432`) and Redis (`16379`) avoid collisions with local system services. Override via `POSTGRES_HOST_PORT` / `REDIS_HOST_PORT`.

---

## Local Development, Testing & Load Generation

Requires Python 3.12 and [`uv`](https://docs.astral.sh/uv/).

```bash
# Install dependencies
uv sync

# Lint & formatting checks
uv run ruff check .
uv run ruff format --check .

# Fast unit & API suite (SQLite + in-memory cache/rate-limiter)
uv run pytest -v

# Full integration suite against Docker Postgres & Redis
TEST_DATABASE_URL="postgresql+asyncpg://linkpulse:linkpulse@localhost:15432/linkpulse" \
TEST_REDIS_URL="redis://localhost:16379/1" \
uv run pytest -v

# Database migrations
uv run alembic upgrade head
uv run alembic revision --autogenerate -m "describe change"

# Generate live traffic for Grafana/Prometheus charts
uv run python scripts/load_test.py --base-url http://localhost:8000 --duration 30 --concurrency 4
```

---

## API Reference

| Method & Path | Access | Description |
| :--- | :--- | :--- |
| `GET /` | Public | Built-in HTML UI |
| `POST /api/auth/register` | Public (rate-limited) | Create account, sets `HttpOnly` JWT cookie & returns Bearer token |
| `POST /api/auth/login` | Public (rate-limited) | Authenticate & set session cookie / return Bearer token |
| `POST /api/auth/logout` | Public | Clear session cookie |
| `GET /api/auth/me` | Authenticated | Return current user profile |
| `POST /api/links` | Public or Auth | Create public link (anonymous) or private owned link (authenticated) |
| `GET /api/links?limit=20` | Public or Auth | List public links (anonymous) or your private links (authenticated) |
| `GET /api/links/{code}/stats` | Public or Owner | Click analytics (private links require owner authentication) |
| `DELETE /api/links/{code}` | Owner only | Delete owned link (cascades clicks & evicts cache) |
| `GET /{code}` | Public | `302` redirect (`X-Cache: HIT\|MISS`, `410` if expired) |
| `GET /health` · `GET /ready` | Public | Liveness (`version` SHA) & DB/cache readiness probes |
| `GET /metrics` | Bearer token (prod) | Prometheus exposition format |

---

## Configuration (Environment Variables)

See [.env.example](.env.example) and [render.yaml](render.yaml):

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `APP_ENV` / `APP_VERSION` | `development` / `dev` | Environment tag & git SHA baked into Docker build |
| `BASE_URL` | `http://localhost:8000` | Public base URL for short links & redirect-loop validation |
| `DATABASE_URL` | `postgresql+asyncpg://...` | Async Postgres URL (auto-normalizes `postgres://` & `sslmode`) |
| `REDIS_URL` | *(empty)* | Redis URL; falls back to in-memory TTL cache/limiter when unset |
| `JWT_SECRET_KEY` | *(dev fallback)* | Strong 32+ char secret for HS256 JWT signing in production |
| `IP_HASH_SALT` | `linkpulse-dev-salt` | Salt for SHA-256 visitor IP hashing |
| `LOG_LEVEL` / `LOG_FORMAT` | `INFO` / `json` | Structured logging level & format (`json` or `console`) |
| `SENTRY_DSN` | *(empty)* | Enables Sentry error & performance tracking |
| `METRICS_TOKEN` | *(empty)* | Optional Bearer token protecting `/metrics` |
| `RATE_LIMIT_WRITE_MAX` / `RATE_LIMIT_AUTH_MAX` | `30` / `10` | Per-IP rate limits per `RATE_LIMIT_WINDOW_SECONDS` (`60s`) |
| `ALLOW_PRIVATE_URLS` | `false` | Blocks localhost/private/SSRF target URLs when `false` |
| `ENABLE_DEBUG_ENDPOINTS` | `false` | Mounts `POST /api/debug/error` for incident drills when `true` |

---

## Roadmap

- [x] **Phase 0** — Repository setup
- [x] **Phase 1** — Core FastAPI app, database migrations, hybrid cache, built-in HTML UI, tests & Docker
- [x] **Phase 2** — Structured logging, `/health` & `/ready`, Prometheus + Grafana local stack, Sentry SDK & production hardening
- [x] **Phase 3** — GitHub Actions CI (`ruff`, `pytest` w/ Postgres & Redis, `pip-audit`, container smoke test & GHCR publishing)
- [x] **Phase 4** — Live Render deployment, Neon Postgres, automated CD pipeline, Sentry & Grafana Cloud monitoring/alerts
- [x] **Phase 5** — Hybrid Argon2/JWT authentication, custom SVG brand logo, incident/rollback runbook & portfolio polish
