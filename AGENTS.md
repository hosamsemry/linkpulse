# AGENTS.md — LinkPulse

Guidance for AI coding agents working in this repository.

## Overview

**LinkPulse** is a FastAPI URL shortener & click analytics service built for production CI/CD, cloud deployment (Render + Neon Postgres), and observability (structured JSON logs, Prometheus + Grafana, Sentry).

- **Runtime**: Python 3.12 (pinned in `.python-version`), managed with `uv` (`pyproject.toml` + `uv.lock`)
- **Web / ORM**: FastAPI, Uvicorn, SQLAlchemy 2 (async + `asyncpg`), Alembic, Jinja2
- **Cache & Rate Limit**: Redis (`redis.asyncio`) when `REDIS_URL` is set, with automatic in-memory fallback (`cachetools.TTLCache` / `InMemoryRateLimiter`)
- **Observability**: `structlog` JSON logs, `prometheus-fastapi-instrumentator` + `prometheus-client`, `sentry-sdk`

## Repository Map

- `app/main.py` — `create_app()` factory, lifespan resource setup/teardown, unhandled 500 JSON handler, router registration
- `app/config.py` — `Settings` (`pydantic-settings`) and `async_database_url` normalizer (handles Neon/Render `postgres://` & `sslmode`)
- `app/db.py` — Async SQLAlchemy engine/session factory (pool tuning for serverless Postgres) and `DbSession` dependency alias
- `app/models.py` / `app/schemas.py` — `User`, `Link` & `ClickEvent` ORM models and Pydantic request/response schemas
- `app/auth.py` — Argon2id password hashing, HS256 JWT tokens, `HttpOnly` cookie helpers, `OptionalUser` & `CurrentUser` dependencies
- `app/cache.py` / `app/rate_limit.py` — Pluggable Redis + in-memory cache and per-IP write/auth rate limiter
- `app/logging_config.py` / `app/metrics.py` / `app/observability.py` — `structlog` + `X-Request-ID` + security headers middleware, Prometheus metrics, Sentry init
- `app/services.py` — Base62 code generation, IP extraction/hashing, SSRF/loop URL validation, background click persistence
- `app/routers/` — `health.py`, `auth.py`, `api.py`, `ui.py`, `redirect.py`
- `app/static/logo.svg` / `app/templates/index.html` — Custom SVG logo/favicon and self-contained HTML/CSS/JS UI (no external CDNs; non-HTTPS clipboard fallback; dev footer hidden in prod)
- `.github/workflows/` — `ci.yml` (lint, Postgres+Redis tests, `pip-audit`, Docker smoke test, GHCR publish) and `cd.yml` (Neon Alembic migrate, Render immutable SHA deploy, smoke test, Sentry release)
- `render.yaml` — Render Blueprint reference for the image-backed web service
- `alembic/` — Async Alembic migration environment and versioned migrations
- `infra/` — Local Prometheus scrape config & Grafana datasource/dashboard provisioning
- `scripts/load_test.py` — Async traffic generator for local/live observability testing
- `tests/` — `pytest` + `httpx` async suite (runs against SQLite/memory by default or real Postgres/Redis via env vars)

## Commands

```bash
# Install / sync dependencies
uv sync

# Lint & format checks
uv run ruff check .
uv run ruff format --check .

# Fast test suite (SQLite + in-memory cache/rate-limiter)
uv run pytest -v

# Integration test suite against Docker Postgres & Redis
TEST_DATABASE_URL="postgresql+asyncpg://linkpulse:linkpulse@localhost:15432/linkpulse" \
TEST_REDIS_URL="redis://localhost:16379/1" \
uv run pytest -v

# Database migrations
uv run alembic upgrade head
uv run alembic revision --autogenerate -m "short description"

# Full local stack (app, postgres, redis, prometheus, grafana)
docker compose up -d --build
docker compose down
```

## Architecture Invariants & Pitfalls

1. **Router order in `app/main.py`**: `redirect.router` (`GET /{code}`) **must** stay registered last so `/`, `/health`, `/ready`, `/metrics`, `/api/*`, and `/docs` always match first. Whenever adding a new top-level route, add its segment to `RESERVED_CODES` in `app/schemas.py`.
2. **No module-level DB/cache singletons**: Create engines, caches, and rate limiters inside `create_app()`'s `lifespan` on `app.state` so tests run isolated.
3. **BackgroundTasks DB sessions**: Never pass a route's `DbSession` into FastAPI `BackgroundTasks` (it closes after response). Open a fresh session from `request.app.state.session_factory` as in `app/services.py:record_click`.
4. **Exception handler & `request_id`**: Starlette's `ServerErrorMiddleware` wraps *outside* user middleware. `RequestLoggingMiddleware` stores `request_id` in `scope["state"]["request_id"]` so `unhandled_exception_handler` can still attach `X-Request-ID` and return JSON `{"detail": ..., "request_id": ...}` after contextvars unwind.
5. **Dual-DB compatibility**: Keep `BIGINT_PK = BigInteger().with_variant(Integer, "sqlite")` on primary keys and ensure queries work on both PostgreSQL 16 and SQLite (tests).
6. **Python 3.12 typing at runtime**: Use two-argument `AsyncGenerator[YieldType, SendType]` (e.g., `AsyncGenerator[None, None]`) rather than single-argument `AsyncGenerator[None]`, which fails at runtime on Python 3.12.
7. **Prometheus cardinality**: Never put unbounded values (raw URLs, short codes, client IPs, request IDs) into Prometheus metric labels.
8. **Redis fault tolerance**: Cache failures must fall back to Postgres, and rate-limiter Redis errors must fail open — never take down redirects on a Redis outage.
9. **Migrations**: Never edit an already-committed migration in `alembic/versions/`; always generate a new revision.
10. **Container signals & proxy**: Keep `exec uvicorn ... --proxy-headers --forwarded-allow-ips='*'` in `Dockerfile` so `SIGTERM` shuts down cleanly and reverse-proxy headers (Render) resolve properly.

## Conventions

- **Style**: Follow `pyproject.toml` Ruff rules (`E`, `F`, `I`, `UP`, `B`, `SIM`, max line length 100). Use FastAPI `Annotated[...]` dependency aliases (`DbSession`) instead of `Depends(...)` defaults.
- **Security**: Never commit `.env` files, DSNs, tokens, or raw PII. Keep `ENABLE_DEBUG_ENDPOINTS=false` by default and `ALLOW_PRIVATE_URLS=false` in production.
- **Tests**: Add or update targeted `pytest` tests for every route, middleware, or config change, and verify with `uv run ruff check .` and `uv run pytest -v`.
- **Commits**: Use conventional commits (`feat(scope): ...`, `fix(scope): ...`, `test(scope): ...`, `chore(scope): ...`, `docs(scope): ...`) grouped into logical units.
