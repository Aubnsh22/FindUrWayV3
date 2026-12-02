# FindUrWayV3

FindUrWayV3 helps job seekers compare a CV or profile with stored vacancies and inspect the origin of job-market figures. It upgrades the existing FindUrWayV2 FastAPI, SQLAlchemy and React application in a **separate repository with preserved history**. The original V2 repository is not a runtime dependency.

This is a **verified local engineering demonstration**, not a production deployment. At the final local check the isolated V3 database held 154 listings: 128 Arbeitnow feed records and 26 clearly labeled synthetic fixtures across 57 locations. Feed contents change. The historical V2 report of 516 listings is not a verified V3 dataset.

## Architecture and data lifecycle

```mermaid
flowchart LR
  A[Adzuna / France Travail / Arbeitnow or demo fixtures] --> B[Airflow daily collection]
  B --> C[Pydantic + Pandera validation]
  C -->|rejected| Q[(Rejected jobs)]
  C -->|direct mode| P[(V3 PostgreSQL)]
  C -->|Kafka mode| K[Kafka normalized jobs topic]
  K --> U[Consumer group: manual offsets]
  U -->|valid, idempotent upsert| P
  U -->|invalid event| D[Dead letter topic]
  P --> T[dbt staging, intermediate, marts]
  P --> S[PySpark historical batch]
  T --> F[FastAPI analytics]
  P --> M[BM25 + role rules + optional embeddings]
  CV[CV / profile] --> M
  M --> F
  F --> R[React dashboard]
```

Airflow owns the schedule and provider collection. Kafka is an optional transport between validation and storage. The producer uses `job_id` as its partition key and publishes version 1 JSON events to `findurwayv3.jobs.normalized.v1` (three partitions). The `findurwayv3-job-persistence-v1` consumer group commits offsets only after PostgreSQL commits. Invalid messages go to `findurwayv3.jobs.deadletter.v1` and `rejected_jobs`. An operational failure exits the consumer without committing the offset, so a restart replays the event. The unique `job_id` constraint makes replay safe. Local Kafka uses one broker and is not fault tolerant.

The [Arbeitnow public feed](https://www.arbeitnow.com/blog/job-board-api) adds listings from several European job sites without an API key; V3 retains the original Arbeitnow listing URL and names the source in results. Its [terms](https://www.arbeitnow.com/terms/) require a link back. It can be disabled with `ARBEITNOW_ENABLED=false`. [LinkedIn's documented job API](https://learn.microsoft.com/en-us/linkedin/talent/job-postings/api/overview) is restricted to approved partners and concerns posting, so V3 offers a **direct LinkedIn search link** constructed from the user's prompt; it does not ingest or rank LinkedIn listings.

`JobEvent` enforces identifiers, timestamps, normalized skills and salary ordering. Pandera checks batch fields and allowed sources. Records are classified as valid, safely repaired or rejected; rejections are retained. The API reports ingestion runs, rejection counts and data origin. External provider failures are not silently replaced by demos; synthetic listings are used only with `DEMO_MODE=true`.

## Components and analytics

| Path | Responsibility |
| --- | --- |
| `backend/app` | FastAPI, PostgreSQL models, collectors, validation, Kafka, search and matching |
| `airflow` | Isolated Airflow Compose stack and daily ingestion DAG |
| `spark` | Explicit-schema DataFrame normalization, joins and skill aggregation |
| `dbt` | PostgreSQL staging, intermediate and mart models with data tests |
| `frontend` | Existing React/Vite dashboard with stored metrics and explanations |
| `evaluation` | Labeled ranking set and comparison against the preserved V2 matcher |
| `AUDIT.md` | Initial audit and repair priorities |

The dbt lineage is `job_listings` → `stg_jobs`, `stg_companies`, `stg_skills` → `int_job_skills` → `fct_job_market`, `mart_skill_demand`, `mart_salary_trends`. Dashboard skill counts read `mart_skill_demand` when available and fall back to listing skills otherwise. Category, location and source counts come from stored listings. Salary figures should only be interpreted when a source provides reliable comparable amounts; the mart excludes demo rows. No fabricated growth percentage is presented as a measured trend.

Matching keeps the existing role-aware deterministic score and adds BM25 lexical relevance. Install `backend/requirements-nlp.txt` and set `NLP_ENABLED=true` to use `all-MiniLM-L6-v2` Sentence Transformers embeddings and cosine similarity. The prompt parser recognizes requested roles, internships, remote work and more than 25 city names; a city or opportunity choice in the form overrides inference. Explicit city and internship constraints are applied before ranking, and duplicate positions are collapsed. Results expose matching skills, missing required skills, semantic relevance, business-rule contribution and a short explanation. Scores are heuristic match scores, **not probabilities of getting hired**. The optional model download and warm-up increase startup time; deterministic scoring remains available without it.

## Local setup (PowerShell, Windows)

Prerequisites: Python 3.12, Node.js 22, Docker Desktop with Compose, Java 17 or 21 for Spark. Run commands from the V3 repository root. Choose unique V3 secrets and never reuse V2 credentials.

```powershell
Copy-Item .env.example .env
# Edit .env: replace POSTGRES_PASSWORD, matching DATABASE_URL password,
# JWT_SECRET and AIRFLOW_FERNET_KEY with unique values.
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt pytest pytest-asyncio
# Generate AIRFLOW_FERNET_KEY after installing dependencies:
.\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
npm ci --prefix frontend
docker compose --env-file .env up -d postgres kafka kafka-init
```

The V3 ports are PostgreSQL `55433`, Kafka `19092`, API `8001`, frontend `5174`, and Airflow `18080`. Compose project names, volumes, topics, database, network and environment files are V3-specific. `.env`, dbt profile, local databases and generated files are ignored by Git.

For a fresh V3 database, the API or ingestion process creates application tables. For a database that already contains V3 data, back it up and apply the **additive** migration before starting updated services:

```powershell
New-Item -ItemType Directory -Force data/backups | Out-Null
docker compose --env-file .env exec -T postgres pg_dump -U findurwayv3 -d findurwayv3 --format=plain > data/backups/findurwayv3-before-migration.sql
Get-Content backend/migrations/001_v3_additive.sql -Raw | docker compose --env-file .env exec -T postgres psql -U findurwayv3 -d findurwayv3
Get-Content backend/migrations/002_opportunity_type.sql -Raw | docker compose --env-file .env exec -T postgres psql -U findurwayv3 -d findurwayv3
```

The backup directory is ignored by Git. Restore only after reviewing the target database. The migration adds columns and tables and does not delete rows.

Start the API and frontend in separate terminals:

```powershell
$env:PYTHONPATH = 'backend'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001
```

```powershell
npm --prefix frontend run dev -- --host 127.0.0.1
```

Open `http://localhost:5174`, `http://localhost:8001/docs`, and `http://localhost:8001/ready`. Alternatively, `docker compose --env-file .env up -d --build api` runs the API in Docker. The frontend Vite proxy targets port 8001.

### Ingestion and orchestration

With `DEMO_MODE=true` in `.env`, providers yield clearly labeled synthetic fixtures when credentials are absent. For direct persistence set `INGESTION_TRANSPORT=direct`; for event transport set it to `kafka` and run the consumer. Set provider variables in `.env` for live collection, then disable demo mode. Live provider authentication was not verified here.

```powershell
$env:PYTHONPATH = 'backend'
.\.venv\Scripts\python.exe -m app.pipeline.ingest
docker compose --env-file .env --profile streaming up -d --build consumer
docker compose -f airflow/docker-compose.yml --env-file .env up -d --build airflow
docker compose -f airflow/docker-compose.yml --env-file .env exec airflow airflow dags unpause findurwayv3_job_ingestion
docker compose -f airflow/docker-compose.yml --env-file .env exec airflow airflow dags test findurwayv3_job_ingestion 2026-12-01
```

Airflow joins the V3 application network, so start the main Compose stack first. The DAG runs daily, has two task retries, and is safe to rerun because listing persistence is idempotent. `airflow dags test` is a local, manually dated demonstration. Airflow metadata lives in a separate V3 volume. The standalone service is intended for local use.

### dbt and Spark

```powershell
.\.venv\Scripts\python.exe -m pip install dbt-postgres pyspark
# Optional for semantic matching and the --semantic evaluation:
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-nlp.txt
Copy-Item dbt/profiles.example.yml dbt/profiles.yml
$dbtLine = Get-Content .env | Where-Object { $_ -match '^POSTGRES_PASSWORD=' } | Select-Object -First 1
$env:DBT_PASSWORD = $dbtLine.Substring('POSTGRES_PASSWORD='.Length)
.\.venv\Scripts\dbt.exe run --project-dir dbt --profiles-dir dbt
.\.venv\Scripts\dbt.exe test --project-dir dbt --profiles-dir dbt
.\.venv\Scripts\python.exe -m spark.benchmark 100000
```

Spark is a reproducible batch example over a generated 100,000-row dataset, separate from the live V3 database. It applies an explicit schema, handles missing fields, deduplicates, filters, explodes skills, joins and aggregates using the DataFrame API. PostgreSQL is more efficient for the current live dataset; Spark becomes useful when a historical batch is large enough to benefit from distributed processing. Repartitioning and joins can cause a network shuffle, so the batch avoids unnecessary repartitioning. `spark.benchmark` reports actual local timing; it does not claim million-row production throughput.

## Tests and measured verification

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pytest -q spark/test_jobs_batch.py
npm --prefix frontend run build
$env:PYTHONPATH = 'backend'
.\.venv\Scripts\python.exe backend/scripts/smoke_api.py
.\.venv\Scripts\python.exe backend/scripts/check_prompt_search.py
.\.venv\Scripts\python.exe evaluation/evaluate.py --semantic
```

Measured on the local V3 environment on 2026-12-02:

- Backend suite: **41 passed**. Spark transformation test: **1 passed** in a Python environment with PySpark installed. Frontend production build: passed; Vite reported a bundle over 500 kB.
- PostgreSQL/Kafka integration: the initial 20 demo events persisted and replayed without duplicates. One deliberately invalid event reached the dead letter topic and `rejected_jobs`. A later feed run added 128 real Arbeitnow rows and six more synthetic rows; source snapshots changed between runs.
- Airflow DAG import and three `dags test` runs succeeded: direct mode, Kafka replay mode, and Kafka mode with the Arbeitnow feed. The V3 consumer processed the events; repeated identifiers did not add duplicate rows.
- dbt built **7 models** over 154 rows and passed **19 tests** on isolated PostgreSQL. The API smoke check returned ready, 154 stored jobs, 50 search hits, 20 matching results, mixed demo/real origin and `dbt_mart_skill_demand` as its skill metric source.
- Prompt checks returned one Tangier data engineering internship fixture and 13 real Berlin software engineering listings from Arbeitnow. The direct LinkedIn link was present but its external results were not ingested.
- The Docker API returned `/ready` and 154 stored jobs, and a Berlin marketing internship prompt returned one real Arbeitnow listing. The Vite proxy served the same market response.
- Spark processed **100,000 synthetic rows in 14.79 seconds** on local `local[2]` with Java 21. The result had 50,000 rows per category and two distinct skills per category. This is a local benchmark, not a distributed throughput claim.
- `EXPLAIN (ANALYZE, BUFFERS)` for the indexed `(source, category)` lookup returned two rows with **0.111 ms execution time** on this tiny dataset. This result cannot predict large-table latency.

Ranking evaluation used five manually labeled queries and eight jobs. At K=3, the preserved V2 fallback, BM25, semantic-only and hybrid variants all measured **Precision@3 0.533, Recall@3 1.0, MRR 1.0, nDCG@3 1.0**. Mean per-query latency was 5.15 ms for V2 fallback, 0.54 ms for BM25, 105.31 ms for semantic-only and 146.86 ms for hybrid in the warm local run. The set is small and easy, so it shows no quality improvement from embeddings; the extra latency is a real cost. Reproduce with `evaluation/evaluate.py` and `evaluation/labeled_jobs.json`.

GitHub Actions runs backend tests, the frontend build and a separate Spark test. Database, Kafka, Airflow and dbt integration checks require local Docker and are not claimed as CI checks.

## Limits and safety

- External Adzuna and France Travail credentials were unavailable, so live authentication, pagination and rate-limit behavior have unit coverage but no successful live integration test.
- The free Arbeitnow feed covers primarily European jobs, does not guarantee a match in a requested city, and can change or revoke access. Stored listings have no automated expiry check yet. LinkedIn remains an external search link because approved API access is unavailable.
- Local Kafka is a one-broker PLAINTEXT demonstration. Add authentication, replication, retention policy, lag export, deployment supervision and capacity testing before production traffic. The consumer exits on an operational error and relies on restart/replay; it has no bounded retry queue for transient database failures.
- Airflow standalone uses SQLite metadata for local demonstration. Use a supported multi-service Airflow deployment and external metadata database for shared environments.
- The React dashboard was visually checked on the Insights page. A full cross-browser flow and large-data UX load test have not been completed.
- The historical V2 Git history contains credentials committed in an old Compose file. Current V3 files remove them, but preserving history retains old commits. The credential owner should rotate those keys. Do not copy V2 secrets into V3.
- There is no production deployment evidence or service-level reliability measurement. Demo rows and observed metrics are labeled; the salary mart excludes demo data.

## Engineering decisions in plain language

- **Kafka with Airflow:** Airflow decides *when* to collect; Kafka buffers normalized events so storage can process them independently.
- **Partitions, offsets, groups:** a partition is an ordered slice of a topic; an offset is a record position; a consumer group shares partitions among its members. `job_id` keeps events for one job on one partition.
- **Consumer recovery:** PostgreSQL commits first, then Kafka offset commits. On failure before the offset commit, the event returns; the unique job ID prevents a second row.
- **Spark versus pandas:** pandas is simpler for small in-memory data. Spark's DataFrames can split much larger batches across workers; a shuffle happens when a join, group or repartition moves records between partitions.
- **dbt beyond SQL:** dbt makes SQL transformations a dependency graph with repeatable builds, model documentation and automated data tests.
- **Data contract:** it states which fields, types and value rules a record must satisfy, and routes bad records to a visible rejection path.
- **BM25 and embeddings:** BM25 rewards exact relevant terms; embeddings can connect related wording. Role rules keep required skills visible. The small evaluation did not show a hybrid quality gain.
- **Ranking metrics:** Precision@K measures relevant results among the top K, Recall@K measures how many labeled relevant jobs were found, MRR rewards an early first relevant result, and nDCG rewards good ordering throughout the top K.
- **Idempotency:** namespaced job IDs, a unique database constraint, conflict-safe inserts and post-commit Kafka offsets let scheduled retries and replay avoid duplicate listings.

## CV-ready achievements (verified local scope)

- Built a validated Airflow-to-Kafka ingestion path with manual offset commits, dead letter handling and idempotent PostgreSQL persistence; verified 20-event replay without duplicate rows.
- Implemented explicit-schema PySpark transformations over 100,000 synthetic records and seven dbt analytics models with 19 passing data tests.
- Added explainable BM25, role-aware and optional embedding-based job ranking, then measured all variants against a labeled dataset without overstating the result.
