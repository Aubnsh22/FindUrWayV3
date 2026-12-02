# FindUrWayV3 continuation progress

Updated: 2026-12-02. This file records verified work and the next implementation steps; it does not claim the full mission is complete.

## Completed in this continuation

- Added configurable Greenhouse, Lever and Ashby public employer board adapters. The shipped board set contains Taptap Send, Harmattan AI, Theodo and RWS, discovered through their public careers pages.
- Added source-side validation of ATS board tokens and official posting URL hosts, retryable requests, Lever pagination, unlisted Ashby filtering, and source-specific collection failure accounting.
- Added SmartRecruiters' documented public Posting API for Moroccan postings from Inetum, ALTEN, Digital Virgo and Scalian. Detail requests enrich descriptions with bounded concurrency; one failed detail request does not fail the whole board.
- Added Coface and TRIGO to the same authorized public Posting API. Targeted ingestion on 2026-12-02 inserted 8 Coface and 22 TRIGO real records with zero rejected rows. Coface's original listing confirms a Casablanca DataLab PFE internship mentioning AI/ML; TRIGO has a Tangier AI Engineer PFE listing. The V3 database now has 1,088 real source records and 26 synthetic fixtures.
- Reused the existing Pandera/Pydantic ingestion and idempotent PostgreSQL persistence path. Added source registry endpoint `/api/jobs/sources` with operational runs, observed locations, stored counts and explicit link-only LinkedIn/Indeed entries.
- Live collection on 2026-12-02 stored 140 Arbeitnow records, 486 real ATS listings and 462 SmartRecruiters listings (Inetum 146, ALTEN 190, Digital Virgo 26, Scalian 70, Coface 8, TRIGO 22). The working V3 database now holds 1,114 source-unique records: 1,088 real and 26 synthetic. A location-string heuristic identifies 501 Morocco-related real listings, including 27 records classified as internships and 11 titles containing PFE. These counts are **not** a verified geographic classifier or a canonical cross-source unique count. Feed contents change.
- Added conditional live search (local first, external if thin), five-minute request cache/coalescing, a bounded provider search, ingestion of valid live results, and ordinary-search exclusion of demo/expired jobs. LinkedIn and Indeed are labeled direct external links.
- Added deterministic English/French/Arabic/Darija intent parsing for Moroccan city aliases, internship/PFE, paid-only, unpaid exclusion and junior constraints. Hard constraints are reapplied after retrieval.
- Added additive freshness migration 003, per-listing first/last-seen and feed status, plus conservative two-poll expiry only after successful complete employer-board snapshots. A V3 database backup was made before migration at ignored `data/backups/findurwayv3-before-003.dump`.
- dbt staging now excludes synthetic and expired rows. Seven models built over 1,088 search-visible real rows and 20 data tests passed. The market API reports 1,088 real, 26 synthetic, 1,048 active-on-last-poll, 501 approximate Morocco, using `dbt_mart_skill_demand`.
- Added an authenticated conversational search API and React Assistant page. A four-node LangGraph workflow applies validated intent, local SQL retrieval, conditional permitted-feed retrieval, BM25 ranking and source-backed explanations. LangChain can use optional Ollama structured profession extraction; no local model was run. Persistent PostgreSQL state retains user-isolated filters for 30 days without prompt transcripts or CV bodies, and offers reset.
- Added migration 004 after a V3 backup at ignored `data/backups/findurwayv3-before-004.dump`; exercised the rebuilt Docker API with a temporary sanitized account. Darija PFE search returned seven real listings, refinement retained PFE, and reset returned 204. The account was removed after verification.
- Backend regression: 78 passed. Frontend production build passed. `/api/jobs/sources` reported 15 entries including two link-only sources. The assistant UI could not be visually checked because the browser preview host was unavailable.

## Current work

- Continue authorized Moroccan source discovery and measure source diversity and freshness.
- Expand multilingual relevance evaluation using difficult labeled prompts before adding costly vector and reranking stages.

## Architectural decisions

- ATS feeds are identified in configuration, not supplied by an end user, to keep outbound hosts fixed and prevent SSRF.
- Public job-board GET APIs are used only for listed/published postings. Application submission is always delegated to the original employer URL.
- LinkedIn and Indeed appear as external search links only, never as ingested listings.
- The graph uses trusted fixed-host adapters. The optional model can propose only a profession that appears in the user text; hard filters come from deterministic parsing. A provider outage leaves local results available and is reported in the response.
- Generic job or internship prompts now keep the profession open instead of defaulting to software engineering. The parser retains unlisted explicit professions, and a follow-up can replace a prior profession without losing the internship or city filters.
- Corrected exact role retrieval so an AI PFE query can match a DataLab title when the original description confirms AI/ML. Both main matching and assistant flows show separate, reason-labeled nearby Moroccan opportunities when exact results are absent. Broad searches rank Moroccan locations first, and near-identical response cards are collapsed conservatively with all source links retained. Short prompts use a labeled query-relevance heuristic; CV compatibility is only shown when actual skills are present. Removed a hardcoded software-engineering message and invented quick-fill experience from the frontend.
- Started the previously stopped Airflow standalone scheduler, confirmed the ingestion DAG is unpaused and its scheduler heartbeat is alive, and added `restart: unless-stopped` to the isolated Airflow Compose service. The next unattended daily collection remains to be observed; automatic runs require Docker to remain available.
- Graph state is ephemeral for each request; only structured filters and result IDs are persisted per user. This avoids storing sensitive CV content in graph checkpoints.
- Exact user constraints remain exact in the primary result set. Nearby suggestions are separate cards with the relaxed criterion stated; no missing salary, PFE status or candidate qualification is invented.
- A listing is marked active only after a successful source feed observation. Two successful complete board polls and a 24-hour gap are required before missing records expire; failures and implausible volume drops do not trigger reconciliation.

## Remaining work / limitations

- Moroccan job boards named in the mission have no verified authorized API integration yet. Direct links and permitted feeds require individual source review.
- Employer boards broaden coverage but are not a representative sample of the Moroccan market; Moroccan internship/PFE classification is title/type-based and may miss edge cases. Of 1,088 real rows, 40 have unknown current status from an earlier feed pass.
- Cross-source canonical deduplication and durable source references, provider-specific checkpoints and vector indexing remain incomplete. Snapshot expiry is implemented for complete direct-mode employer-board polls, not partial feeds or Kafka publication mode.
- The current LangGraph workflow is bounded and useful but has no vector retrieval, cross-encoder, query-refinement loop or free-form RAG. Optional Ollama extraction was not exercised. Larger NLP evaluations, live Spark analytics, alerts, frontend redesign and screenshots remain future stages. Existing V3 deterministic matching, Kafka, Airflow, Spark and dbt baseline remain in place.

## Verification / reproduction

From repository root, with the V3 `.env` and running V3 PostgreSQL:

```powershell
.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
$env:PYTHONPATH='backend'
.venv\Scripts\python.exe -m app.pipeline.ingest
cd backend
..\.venv\Scripts\python.exe -m pytest -q tests/test_ats_source.py tests/test_pipeline.py
```

The verified public API documentation is [Greenhouse Job Board](https://docs.greenhouse.io/job-board), [Lever Postings API](https://github.com/lever/postings-api), [Ashby Job Postings API](https://developers.ashbyhq.com/docs/public-job-posting-api) and [SmartRecruiters Posting API](https://developers.smartrecruiters.com/reference/v1listpostings). Board identifiers can be changed through `ATS_BOARDS` and `SMARTRECRUITERS_COMPANIES` in the V3 environment.

## Next steps

1. Add cross-source canonical references and evaluated conservative deduplication.
2. Increase legitimate Moroccan coverage by verifying more employer feeds and permitted provider APIs.
3. Expand retrieval evaluation beyond the prior five-query baseline, then integrate vector/rerank only if measured useful.
4. Add more conversational constraints, difficult multilingual tests, grounded comparison answers and measured retrieval latency.
