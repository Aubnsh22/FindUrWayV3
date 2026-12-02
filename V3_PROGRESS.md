# FindUrWayV3 continuation progress

Updated: 2026-12-02. This file records verified work and the next implementation steps; it does not claim the full mission is complete.

## Completed in this continuation

- Added configurable Greenhouse, Lever and Ashby public employer board adapters. The shipped board set contains Taptap Send, Harmattan AI, Theodo and RWS, discovered through their public careers pages.
- Added source-side validation of ATS board tokens and official posting URL hosts, retryable requests, Lever pagination, unlisted Ashby filtering, and source-specific collection failure accounting.
- Added SmartRecruiters' documented public Posting API for Moroccan postings from Inetum, ALTEN, Digital Virgo and Scalian. Detail requests enrich descriptions with bounded concurrency; one failed detail request does not fail the whole board.
- Reused the existing Pandera/Pydantic ingestion and idempotent PostgreSQL persistence path. Added source registry endpoint `/api/jobs/sources` with operational runs, observed locations, stored counts and explicit link-only LinkedIn/Indeed entries.
- Live collection on 2026-12-02 stored 486 real ATS listings plus 432 real SmartRecruiters listings (Inetum 146, ALTEN 190, Digital Virgo 26, Scalian 70). The working V3 database now holds 1,084 source-unique records: 1,058 real and 26 synthetic. A location-string heuristic identifies 471 Morocco-related real listings, including 21 records classified as internships and seven titles containing PFE. These counts are **not** a verified geographic classifier or a canonical cross-source unique count. Feed contents change.
- Added conditional live search (local first, external if thin), five-minute request cache/coalescing, a bounded provider search, ingestion of valid live results, and ordinary-search exclusion of demo/expired jobs. LinkedIn and Indeed are labeled direct external links.
- Added deterministic English/French/Arabic/Darija intent parsing for Moroccan city aliases, internship/PFE, paid-only, unpaid exclusion and junior constraints. Hard constraints are reapplied after retrieval.
- Added additive freshness migration 003, per-listing first/last-seen and feed status, plus conservative two-poll expiry only after successful complete employer-board snapshots. A V3 database backup was made before migration at ignored `data/backups/findurwayv3-before-003.dump`.
- dbt staging now excludes synthetic and expired rows. Seven models built over 1,058 search-visible real rows and 20 data tests passed. The market API reports 1,058 real, 26 synthetic, 1,018 active-on-last-poll, 471 approximate Morocco, using `dbt_mart_skill_demand`.
- Backend regression: 58 passed. Frontend production build passed. Local API demonstrated seven real Casablanca PFE results for a Darija prompt with no external call, and `/api/jobs/sources` reported 13 entries including two link-only sources.

## Current work

- Continue authorized Moroccan source discovery and measure source diversity and freshness.
- Build structured conversational search on the deterministic retrieval path, then evaluate against difficult multilingual prompts.

## Architectural decisions

- ATS feeds are identified in configuration, not supplied by an end user, to keep outbound hosts fixed and prevent SSRF.
- Public job-board GET APIs are used only for listed/published postings. Application submission is always delegated to the original employer URL.
- LinkedIn and Indeed appear as external search links only, never as ingested listings.
- A listing is marked active only after a successful source feed observation. Two successful complete board polls and a 24-hour gap are required before missing records expire; failures and implausible volume drops do not trigger reconciliation.

## Remaining work / limitations

- Moroccan job boards named in the mission have no verified authorized API integration yet. Direct links and permitted feeds require individual source review.
- Employer boards broaden coverage but are not a representative sample of the Moroccan market; Moroccan internship/PFE classification is title/type-based and may miss edge cases. Of 1,058 real rows, 40 have unknown current status from an earlier feed pass.
- Cross-source canonical deduplication and source references, provider-specific checkpoints and persistent query intent are not yet complete. Snapshot expiry is implemented for complete direct-mode employer-board polls, not partial feeds or Kafka publication mode.
- LangChain, LangGraph, pgvector, reranking, conversation memory, larger NLP evaluations, live Spark analytics, alerts, frontend redesign and screenshots remain future stages. Existing V3 deterministic matching, Kafka, Airflow, Spark and dbt baseline remain in place.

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
3. Build persistent multilingual conversational intent and a bounded LangGraph workflow on top of the stable search path.
4. Expand retrieval evaluation beyond the prior five-query baseline, then integrate vector/rerank only if measured useful.
