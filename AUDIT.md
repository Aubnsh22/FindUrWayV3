# V3 baseline audit (2026-12-01)

## Working in the inherited source

- FastAPI routers, SQLAlchemy models, React/Vite pages, role-aware scoring, two provider adapters, and pytest cases are present.
- The V2 Git history was cloned into this separate repository. The V3 working tree was clean before edits.
- Docker and Node CLIs are installed; local PostgreSQL service exists.

## Broken or unsafe at baseline

- `python -m pytest -q backend/tests` stops at import: `ModuleNotFoundError: sqlalchemy`. The manifest combines API, heavyweight NLP and Airflow dependencies, making a basic local setup difficult.
- Docker Desktop engine is unavailable. Existing Compose files cannot be exercised here.
- The primary Airflow DAG overwrites `DATABASE_URL` on Linux and points at the V2 database. It mutates process environment while importing.
- `airflow/docker-compose.yml` contains committed provider credentials and an insecure default Airflow administrator. Secrets in Git history require rotation by their owner.
- API health always says the database is connected. Search ignores pagination and filters. Trending skill and category counts are fixed numbers. Market insights also contain illustrative figures that are presented as current data.
- Provider failures silently fall back to example listings. Example listings use real company names and can be mistaken for live vacancies. Adzuna IDs are not namespaced by country/source. France Travail salary parsing ignores units.
- CV upload advertises DOCX but does not support it; PDF fallback tries to read an already consumed stream. Errors can reveal internal exception strings.
- Saved jobs allow anonymous server-side storage shared across users. The browser has its own anonymous local storage flow. A database uniqueness constraint is absent.
- No schema migration history, explicit data contract, ingestion run log, Kafka consumer, Spark batch, dbt models, or ranking evaluation exists.

## Incomplete or unverified

- The historical 516 listings and 27 passing tests are unverified. External provider authentication and a live database were not exercised in the baseline.
- The duplicate `backend/airflow_docker` deployment and old local setup scripts do not form a supported V3 path.
- Frontend browser flows were not yet exercised; Vite dependencies were absent at baseline.

## Repair order

1. Isolate environment/database/Compose resources and remove live secrets from current files.
2. Make health, authentication, provider errors, ingestion, and dashboard data truthful and testable.
3. Add validated, idempotent event processing and the analytics/NLP extensions.
4. Verify each component, then document precisely which infrastructure integrations were and were not exercised.
