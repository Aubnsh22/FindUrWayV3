# FindUrWayV3

FindUrWayV3 helps job seekers compare a CV or profile with stored vacancies and inspect the origin of job-market figures. It upgrades the existing FindUrWayV2 FastAPI, SQLAlchemy and React application in a **separate repository with preserved history**. The original V2 repository is not a runtime dependency.

This is a **verified local engineering demonstration**, not a production deployment. On 2026-12-02 the isolated V3 database held **1,088 source-unique real records** and **26 synthetic fixtures**. A location-string heuristic identified 501 Morocco-related records, including 27 classified internships and 11 titles containing PFE. Of the real records, 1,048 were observed in a successful recent source poll and 40 have unknown current status. These are collected-source counts, not a census of the Moroccan job market or a cross-source canonical-unique count. Feed contents change.

## Architecture and data lifecycle

```mermaid
flowchart LR
  A[Adzuna / France Travail / Arbeitnow / employer ATS feeds] --> B[Airflow daily collection]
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
  P --> L[Local-first search]
  A -->|when local results are thin| L
  L --> M
  L --> G[LangGraph bounded search]
  G -->|validated intent + BM25| F
  G -->|thin results| A
  O[Optional Ollama via LangChain] -->|profession extraction only| G
  X[(User-scoped conversation filters)] <--> G
  CV[CV / profile] --> M
  M --> F
  F --> R[React dashboard]
```

Airflow owns the schedule and provider collection. Kafka is an optional transport between validation and storage. The producer uses `job_id` as its partition key and publishes version 1 JSON events to `findurwayv3.jobs.normalized.v1` (three partitions). The `findurwayv3-job-persistence-v1` consumer group commits offsets only after PostgreSQL commits. Invalid messages go to `findurwayv3.jobs.deadletter.v1` and `rejected_jobs`. An operational failure exits the consumer without committing the offset, so a restart replays the event. The unique `job_id` constraint makes replay safe. Local Kafka uses one broker and is not fault tolerant.

The [Arbeitnow public feed](https://www.arbeitnow.com/blog/job-board-api) adds listings from several European job sites; V3 retains original URLs and source labels. Its [terms](https://www.arbeitnow.com/terms/) require a link back. Configured employer adapters use the documented public job feeds of [Greenhouse](https://docs.greenhouse.io/job-board), [Lever](https://github.com/lever/postings-api), [Ashby](https://developers.ashbyhq.com/docs/public-job-posting-api) and [SmartRecruiters](https://developers.smartrecruiters.com/reference/v1listpostings). SmartRecruiters collection is restricted to public Moroccan postings for selected employers. LinkedIn and Indeed are **direct external search links**, never represented as ingested results.

| Public feed | Real rows observed locally | Morocco scope |
| --- | ---: | --- |
| Arbeitnow | 140 | International / remote feed |
| Taptap Send, Harmattan AI, Theodo, RWS ATS boards | 486 | Employer-specific, mixed geography |
| Inetum, ALTEN, Digital Virgo, Scalian, Coface, TRIGO on SmartRecruiters | 462 | API `country=ma` |
| Adzuna / France Travail | 0 live-authenticated in this environment | Credentials unavailable |

These rows sum to the 1,088 real source records; current source counts can be inspected through `/api/jobs/sources`. The six SmartRecruiters boards contributed 462 Moroccan records at the collection time. Coface's public board includes a Casablanca DataLab PFE listing whose source description explicitly mentions artificial intelligence and machine learning; TRIGO adds a Tangier AI Engineer PFE listing. [Coface's listing](https://jobs.smartrecruiters.com/Coface/744000156352470-stages-pfe-2026-2027-datalab-pre-embauche-) and [TRIGO's listing](https://jobs.smartrecruiters.com/trigo/744000164003059) are original employer links. `ATS_BOARDS` and `SMARTRECRUITERS_COMPANIES` configure the allowlisted employer identifiers. The public ATS API hosts are fixed in code, so a user's prompt cannot choose an outbound network target.

`JobEvent` enforces identifiers, timestamps, normalized skills and salary ordering. Pandera checks batch fields and allowed sources. Records are classified as valid, safely repaired or rejected; rejections are retained. The API reports ingestion runs, rejection counts, source freshness and data origin. External provider failures are not silently replaced by demos; synthetic listings are used only with `DEMO_MODE=true` and excluded from ordinary search and dbt market metrics. Complete employer-board polls update first/last-seen status. Missing records become stale, then expired only after a second successful complete poll and at least 24 hours; a failed or implausibly small poll does not expire rows.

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

Matching keeps the existing role-aware deterministic score and adds BM25 lexical relevance. Install `backend/requirements-nlp.txt` and set `NLP_ENABLED=true` to use `all-MiniLM-L6-v2` Sentence Transformers embeddings and cosine similarity in the existing matching endpoint. A deterministic parser recognizes English, French, Arabic and common Moroccan Darija phrasing for roles, internships, PFE, city aliases, paid-only and junior constraints. It is rule-based, so this is **partial multilingual coverage**, not a validated general language model. A city or opportunity choice in the form overrides inference. Hard constraints are reapplied after retrieval; exact canonical URLs are collapsed while distinct requisitions with the same title remain separate. The original matching endpoint exposes matching and missing required skills, semantic relevance and business-rule contribution. Scores are heuristic match scores, **not probabilities of getting hired**.

The authenticated `/api/assistant/search` endpoint runs a bounded LangGraph workflow: validated intent → local SQL retrieval → conditional permitted-feed retrieval → BM25 ranking and source-backed explanations. Generic prompts keep the profession open; an explicit new profession can replace an earlier one. Its `SearchFilters` model is persisted per user for 30 days, allowing follow-up city, internship and compensation filters without storing a prompt transcript or CV body. `DELETE /api/assistant/conversations/{id}` resets it. The React **Assistant** page displays actual source cards and any provider failure. When exact results are absent, both the assistant and main matching flow show nearby real listings in a separate section, naming the requested criterion each listing does not confirm; direct LinkedIn and Indeed searches remain labeled external links. Moroccan locations rank first for broad searches. Short search prompts receive a **query-relevance** score, while CV evidence is required for a **CV-compatibility** score. LangChain's prompt and Pydantic structured output can extract a profession through a configured local Ollama model; `OLLAMA_ENABLED=false` is the default, and the deterministic parser remains authoritative for mandatory filters. The current graph has no vector-search, cross-encoder or free-form RAG answer stage. LangGraph traces show node names and counts; they are not evidence of an autonomous agent improving relevance. pgvector and cross-encoder reranking are not implemented.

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
docker compose --env-file .env exec -T postgres pg_dump -U findurwayv3 -d findurwayv3 -Fc -f /tmp/findurwayv3-before-migration.dump
docker cp findurwayv3-postgres-1:/tmp/findurwayv3-before-migration.dump data/backups/findurwayv3-before-migration.dump
Get-Content backend/migrations/001_v3_additive.sql -Raw | docker compose --env-file .env exec -T postgres psql -U findurwayv3 -d findurwayv3
Get-Content backend/migrations/002_opportunity_type.sql -Raw | docker compose --env-file .env exec -T postgres psql -U findurwayv3 -d findurwayv3
Get-Content backend/migrations/003_job_freshness.sql -Raw | docker compose --env-file .env exec -T postgres psql -v ON_ERROR_STOP=1 -U findurwayv3 -d findurwayv3
Get-Content backend/migrations/004_search_conversations.sql -Raw | docker compose --env-file .env exec -T postgres psql -v ON_ERROR_STOP=1 -U findurwayv3 -d findurwayv3
```

The backup directory is ignored by Git. Restore only after reviewing the target V3 database; `pg_restore` of a dump is a recovery operation that can replace data. These migrations are additive and do not delete rows.

Start the API and frontend in separate terminals:

```powershell
$env:PYTHONPATH = 'backend'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001
```

```powershell
npm --prefix frontend run dev -- --host 127.0.0.1
```

Open `http://localhost:5174`, `http://localhost:8001/docs`, and `http://localhost:8001/ready`. Alternatively, `docker compose --env-file .env up -d --build api` runs the API in Docker. The frontend Vite proxy targets port 8001.

Sign in at `/login` to use `/assistant`; search filters are isolated to the account. For optional local profession extraction, install and start [Ollama](https://ollama.com/) separately, pull the model configured by `OLLAMA_MODEL`, set `OLLAMA_ENABLED=true`, and restart the API. No Ollama model was run in this verification. The `OLLAMA_BASE_URL` setting must point to a trusted local endpoint; do not send private CV content to an untrusted model server.

### Ingestion and orchestration

With `DEMO_MODE=true` in `.env`, credentialed providers yield clearly labeled synthetic fixtures when credentials are absent. For direct persistence set `INGESTION_TRANSPORT=direct`; for event transport set it to `kafka` and run the consumer. The public ATS and Arbeitnow feeds work without API credentials; set `DEMO_MODE=false` to prevent new fixtures. Adzuna and France Travail live authentication was not verified here.

```powershell
$env:PYTHONPATH = 'backend'
.\.venv\Scripts\python.exe -m app.pipeline.ingest
docker compose --env-file .env --profile streaming up -d --build consumer
docker compose -f airflow/docker-compose.yml --env-file .env up -d --build airflow
docker compose -f airflow/docker-compose.yml --env-file .env exec airflow airflow dags unpause findurwayv3_job_ingestion
docker compose -f airflow/docker-compose.yml --env-file .env exec airflow airflow dags test findurwayv3_job_ingestion 2026-12-01
```

Airflow joins the V3 application network, so start the main Compose stack first. The DAG runs daily, has two task retries, and is safe to rerun because listing persistence is idempotent. `airflow dags test` is a local, manually dated demonstration. Airflow metadata lives in a separate V3 volume. The standalone service is intended for local use.
The daily schedule executes only while the Airflow container and Docker engine are running. The Airflow service uses `restart: unless-stopped` so Docker restarts it after a Docker engine restart; start Docker itself after a machine reboot. Check the scheduler with `docker compose -f airflow/docker-compose.yml --env-file .env exec airflow airflow jobs check --job-type SchedulerJob`.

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

- Backend suite: **78 passed** after the source, search, freshness and matching corrections. Spark transformation test: **1 passed** in the earlier Python environment with PySpark installed; it was not rerun because its transformation code did not change. Frontend production build: passed; Vite reported a bundle over 500 kB.
- PostgreSQL/Kafka integration: the initial 20 demo events persisted and replayed without duplicates. One deliberately invalid event reached the dead letter topic and `rejected_jobs`. A later feed run added 128 real Arbeitnow rows and six more synthetic rows; source snapshots changed between runs.
- Airflow DAG import and three `dags test` runs succeeded: direct mode, Kafka replay mode, and Kafka mode with the Arbeitnow feed. The V3 consumer processed the events; repeated identifiers did not add duplicate rows.
- dbt rebuilt **7 models** over **1,088 real search-visible rows** and passed **20 tests** on isolated PostgreSQL. The market API returned 1,088 real, 26 synthetic excluded from metrics, 1,048 active on a recent source poll, 501 approximate Morocco and `dbt_mart_skill_demand` as its skill metric source.
- A Darija PFE prompt returned **eight real Casablanca PFE listings** from stored employer data without an external provider call. The exact prompt “Find a PFE internship in Casablanca in AI” returned Coface's Casablanca DataLab PFE listing in the rebuilt Docker API with a 95-point **query-relevance heuristic**, not a hiring probability or CV compatibility score. A no-exact-match fixture returned a clearly labeled broader Data Analyst PFE suggestion. Deduplication collapsed 10 near-identical cards in the 1,088-row local dataset while retaining their source links.
- The rebuilt Docker API returned `/ready`, `/api/jobs/sources` and a Casablanca AI PFE search successfully. A sanitized temporary account previously exercised `/api/assistant/search` through Docker against V3 PostgreSQL: a Darija PFE request returned seven real listings before Coface ingestion; a second turn retained PFE while adding Casablanca; reset returned HTTP 204. The temporary account was removed after the check. The browser preview host was unavailable, so the React assistant page has build verification but no visual screenshot.
- Spark processed **100,000 synthetic rows in 14.79 seconds** on local `local[2]` with Java 21. The result had 50,000 rows per category and two distinct skills per category. This is a local benchmark, not a distributed throughput claim.
- `EXPLAIN (ANALYZE, BUFFERS)` for the indexed `(source, category)` lookup returned two rows with **0.111 ms execution time** on this tiny dataset. This result cannot predict large-table latency.

Ranking evaluation used five manually labeled queries and eight jobs. At K=3, the preserved V2 fallback, BM25, semantic-only and hybrid variants all measured **Precision@3 0.533, Recall@3 1.0, MRR 1.0, nDCG@3 1.0**. Mean per-query latency was 5.15 ms for V2 fallback, 0.54 ms for BM25, 105.31 ms for semantic-only and 146.86 ms for hybrid in the warm local run. The set is small and easy, so it shows no quality improvement from embeddings; the extra latency is a real cost. Reproduce with `evaluation/evaluate.py` and `evaluation/labeled_jobs.json`.

GitHub Actions runs backend tests, the frontend build and a separate Spark test. Database, Kafka, Airflow and dbt integration checks require local Docker and are not claimed as CI checks.

## Limits and safety

See the [security notes](docs/security/README.md) for the current-tree secret scan and inherited-history rotation guidance.

- External Adzuna and France Travail credentials were unavailable, so live authentication, pagination and rate-limit behavior have unit coverage but no successful live integration test.
- The free Arbeitnow feed covers primarily European jobs, does not guarantee a match in a requested city, and can change or revoke access. Expiry reconciliation currently covers complete employer-board polls in direct mode; 40 historical rows still have unknown status. LinkedIn and Indeed remain external search links. Moroccan boards such as ReKrute, Emploi.ma and ANAPEC are not ingested because authorized API/feed access has not yet been verified.
- Local Kafka is a one-broker PLAINTEXT demonstration. Add authentication, replication, retention policy, lag export, deployment supervision and capacity testing before production traffic. The consumer exits on an operational error and relies on restart/replay; it has no bounded retry queue for transient database failures.
- Airflow standalone uses SQLite metadata for local demonstration. Use a supported multi-service Airflow deployment and external metadata database for shared environments.
- The React dashboard was previously visually checked on the Insights page. The assistant page and source-status badges passed a production build, but fresh screenshots, a full cross-browser flow and a large-data UX load test have not been completed.
- Federated search uses bounded provider calls and a per-process five-minute cache; it has no distributed cache, provider-specific circuit breaker or persisted checkpoint. Exact-URL deduplication is conservative, and full cross-source canonical identity with durable source references remains future work.
- The LangGraph workflow is currently a small deterministic graph with an optional, **unverified** Ollama extraction branch. Conversation memory stores filters only. There is no pgvector index, multilingual embedding evaluation, cross-encoder, larger relevance benchmark, live Spark batch or real alert delivery. The prior five-query NLP result still shows no measured advantage for embeddings.
- The historical V2 Git history contains credentials committed in an old Compose file. Current V3 files remove them, but preserving history retains old commits. The credential owner should rotate those keys. Do not copy V2 secrets into V3.
- There is no production deployment evidence or service-level reliability measurement. Demo rows and observed metrics are labeled; the salary mart excludes demo data.

## Engineering decisions in plain language

The [interview guide](docs/interview-guide/README.md) explains the implemented architecture, the measured evidence, and advanced concepts still on the roadmap.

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

- Integrated four public employer ATS boards and six Morocco-scoped SmartRecruiters boards, raising observed real source records from 128 to 1,088 with source attribution and freshness controls.
- Built validated Airflow-to-Kafka ingestion with dead letter handling and idempotent PostgreSQL persistence; verified replay of 20 events without duplicate rows.
- Implemented explicit-schema PySpark transformations over 100,000 synthetic rows and seven dbt analytics models with 20 passing data tests.
- Added an authenticated LangGraph job-search workflow with user-isolated conversational filters, conditional permitted-feed retrieval and deterministic provider-failure fallback.
- Compared role-aware, BM25, semantic and hybrid ranking on a labeled set, reporting equal quality and higher embedding latency rather than claiming an unmeasured improvement.
