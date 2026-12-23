# LinkPulse

A production-oriented **URL Shortener & Click Analytics** service built with **FastAPI**, **PostgreSQL**, and **Redis** (with in-memory TTL fallback) to practice real-world **CI/CD**, **live cloud deployment**, and **observability**.

## Stack

- **Backend & UI**: Python 3.12, FastAPI, SQLAlchemy 2 (async), Alembic, Jinja2
- **Storage & Caching**: PostgreSQL, Redis (with in-memory TTL fallback)
- **Observability**: `structlog` JSON logs, Prometheus `/metrics`, Grafana dashboards, Sentry error & release tracking
- **CI/CD & Hosting**: GitHub Actions, GitHub Container Registry (GHCR), Render, Neon PostgreSQL

## Roadmap

- [x] **Phase 0** — Repository setup
- [x] **Phase 1** — Core FastAPI app, database migrations, hybrid cache, built-in HTML UI, tests & Docker
- [ ] **Phase 2** — Structured logging, `/health` & `/ready`, Prometheus + Grafana local stack, Sentry SDK
- [ ] **Phase 3** — GitHub Actions CI (`ruff`, `pytest` w/ Postgres & Redis, `pip-audit`, GHCR publishing)
- [ ] **Phase 4** — Live Render deployment, Neon Postgres, CD pipeline, Sentry releases & Grafana Cloud alerts
- [ ] **Phase 5** — Incident drill, rollback runbook & final documentation
