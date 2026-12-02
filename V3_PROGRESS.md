# FindUrWayV3 continuation progress

Updated: 2026-12-02. This file records verified work and the next implementation steps; it does not claim the full mission is complete.

## Completed in this continuation

- Added configurable Greenhouse, Lever and Ashby public employer board adapters. The shipped board set contains Taptap Send, Harmattan AI, Theodo and RWS, discovered through their public careers pages.
- Added source-side validation of ATS board tokens and official posting URL hosts, retryable requests, Lever pagination, unlisted Ashby filtering, and source-specific collection failure accounting.
- Reused the existing Pandera/Pydantic ingestion and idempotent PostgreSQL persistence path. Added source registry endpoint `/api/jobs/sources` with operational runs, observed locations, stored counts and explicit link-only LinkedIn/Indeed entries.
- Live collection on 2026-12-02 stored 486 additional real listings from the four employer boards: 26 Taptap Send, 187 Harmattan AI, 137 Theodo, 136 RWS. Database totals after collection: 640 listings, 614 marked real, 26 marked synthetic. A simple location-string check found 39 real Morocco-related listings; it is **not** a verified geographic classifier. The 614 are *recently collected* and have not yet been individually verified active.
- Targeted ATS/pipeline tests: 9 passed. Relevant full backend regression: 46 passed.

## Current work

- Improve on-demand federated search and freshness. A successful provider poll must update last-seen timestamps; failed polls must never expire jobs.
- Extend Moroccan city and multilingual intent handling so hard constraints are preserved across the local and live paths.

## Architectural decisions

- ATS feeds are identified in configuration, not supplied by an end user, to keep outbound hosts fixed and prevent SSRF.
- Public job-board GET APIs are used only for listed/published postings. Application submission is always delegated to the original employer URL.
- LinkedIn and Indeed appear as external search links only, never as ingested listings.
- Remote feeds are described as recently collected until a freshness policy and revalidation status are implemented.

## Remaining work / limitations

- Moroccan job boards named in the mission have no verified authorized API integration yet. Direct links and permitted feeds require individual source review.
- Employer boards broaden coverage but are not a representative sample of the Moroccan market; current Morocco volume is low and Moroccan internship/PFE counts are unverified.
- Cross-source canonical deduplication, source references, expiry, provider-specific checkpoints, federated search caching, and persistent query intent are not yet complete.
- LangChain, LangGraph, pgvector, reranking, conversation memory, larger NLP evaluations, live Spark analytics, alerts, frontend redesign and screenshots remain future stages. Existing V3 deterministic matching, Kafka, Airflow, Spark and dbt baseline remain in place.

## Verification / reproduction

From repository root, with the V3 `.env` and running V3 PostgreSQL:

```powershell
$env:PYTHONPATH='backend'
.venv\Scripts\python.exe -m app.pipeline.ingest
cd backend
..\.venv\Scripts\python.exe -m pytest -q tests/test_ats_source.py tests/test_pipeline.py
```

The verified public API documentation is [Greenhouse Job Board](https://docs.greenhouse.io/job-board), [Lever Postings API](https://github.com/lever/postings-api), and [Ashby Job Postings API](https://developers.ashbyhq.com/docs/public-job-posting-api). Board identifiers can be changed through `ATS_BOARDS` in the V3 environment.

## Next steps

1. Ship a conditional federated search path with bounded provider calls and persistence through existing contracts.
2. Add additive freshness/schema migration and source-reference-aware deduplication, with backup and tests.
3. Increase legitimate Moroccan coverage by verifying more employer feeds and permitted provider APIs.
4. Build multilingual structured intent, then a bounded LangGraph workflow on top of the stable search path.
