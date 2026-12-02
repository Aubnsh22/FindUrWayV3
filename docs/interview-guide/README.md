# FindUrWayV3 interview guide

This guide separates what the local V3 project demonstrates from techniques that remain design options. The measured evidence and reproduction commands are in the root [README](../../README.md).

## Collection and data engineering

**Why Airflow and Kafka together?** Airflow triggers the scheduled provider run and records task outcomes. Kafka can carry the normalized job events to a separate persistence consumer. A schedule and an event transport solve different problems; direct ingestion remains available when Kafka is down.

**Partitions, offsets and consumer groups.** A partition is an ordered slice of a topic. An offset identifies a position in that slice. Consumers in the same group divide partitions. V3 partitions by `job_id`, so repeated events for one job use a stable key. The consumer commits an offset after the database transaction. A crash between the database commit and the offset commit may replay the event; the unique job ID and upsert make that replay harmless. This is at-least-once delivery with idempotent storage, not exactly-once processing.

**Dead letters.** An invalid event is recorded in `rejected_jobs` and sent to the dead letter topic, preserving the failure for inspection. An operational database failure leaves the offset uncommitted so the consumer can retry on restart.

**Bronze, Silver and Gold.** Bronze means preserving raw provider evidence, Silver means validated and normalized opportunities, and Gold means analytics-ready aggregates. V3 has rejected raw payloads, normalized listings and dbt marts, but does not yet have a complete durable Bronze store for every accepted provider payload. It would be inaccurate to claim a complete medallion lakehouse.

**Spark versus pandas or SQL.** PostgreSQL is a good fit for V3's roughly one-thousand stored listings and indexed queries. pandas is convenient for moderate in-memory analysis. Spark is useful when historical batches exceed one machine's comfortable memory or need distributed joins and aggregations. The V3 Spark example processed 100,000 synthetic rows locally; it does not prove a large production workload. A Spark shuffle moves rows across partitions, often for a join or `groupBy`; it costs network, memory and disk I/O. Good partitioning and filtering before joins reduce that cost.

**dbt and data contracts.** dbt turns SQL files into a dependency graph with reproducible staging and mart builds, documentation and automated tests. Pandera and Pydantic define incoming field and value rules. A record that fails validation is counted and retained on the rejection path instead of silently disappearing. dbt's 20 data tests passed on the V3 database during this continuation.

**Cross-source duplicates and expiry.** A provider ID stops repeats within one feed. V3 also collapses exact canonical URLs in a search response and preserves source references there. It does not yet persist a cross-source canonical opportunity entity; a fuzzy title match alone could merge distinct requisitions. For employer-board snapshots, V3 marks missing rows stale only after a successful complete poll, then expires them after a second successful poll and at least 24 hours. A provider outage does not cause expiry.

**Federated search.** Search first checks indexed local records. When results are thin, fixed-host permitted providers are queried within limits, then records pass through validation and storage. The user sees source attribution. LinkedIn and Indeed are direct external links, never claimed as ingested feeds.

## Search and AI

**BM25 and embeddings.** BM25 rewards important exact words. Dense embeddings can connect related wording using vector similarity, often cosine similarity. The existing matching endpoint optionally uses Sentence Transformers, while the new assistant graph uses BM25 and structured filtering. Its five-query evaluation measured equal ranking quality across the compared methods and much higher embedding latency; the set is too small to establish a winner.

**Hybrid retrieval and reciprocal rank fusion.** Hybrid search combines lexical and dense candidates. Reciprocal rank fusion can combine positions from multiple result lists without calibrating raw scores. V3 has an earlier hybrid matching option, but the new assistant graph does not yet use vector retrieval or RRF. A pgvector column would store job embeddings in PostgreSQL; an HNSW index would trade build time and memory for faster approximate nearest-neighbor search. Neither is currently implemented.

**Cross-encoder reranking.** A cross-encoder reads the query and one candidate together, often providing a more precise score at higher inference cost. It belongs on a small retrieved set, not the whole database. V3 has not run a cross-encoder experiment, so it is not enabled.

**LangChain versus LangGraph.** LangChain integrates the optional Ollama chat model, a prompt template and Pydantic structured profession output. LangGraph runs the bounded search sequence and chooses whether to consult external sources. Its graph state contains the current query, validated filters, candidates and a trace. It does not expose SQL or arbitrary URLs as LLM tools. The graph has no autonomous refinement loop; that is a future, measurable extension.

**Conversation memory and checkpointing.** V3 persists only user-isolated search filters and recent job IDs in PostgreSQL for 30 days. A follow-up such as “Only Casablanca” keeps the prior internship preference, while an explicit change can replace a city preference. The LangGraph execution state is ephemeral per request; there is no LangGraph PostgreSQL checkpointer or full transcript store. The reset endpoint deletes a conversation.

**RAG and grounded answers.** Retrieval-augmented generation means an answer cites retrieved evidence instead of relying on model memory. V3's current assistant builds deterministic source-backed snippets from stored job fields. It does not yet generate free-form RAG answers or comparative CV advice. A job description is untrusted data and must never become an instruction to the agent.

**Structured output and prompt injection.** The optional model may propose a profession through a validated Pydantic schema. Known roles and all mandatory filters come from deterministic parsing; an unfamiliar proposed role is accepted only if the user actually mentioned it. This limits both hallucinated professions and prompt injection in external text. Ollama was not exercised in the reported integration run.

**Multilingual search.** The deterministic parser handles selected English, French, Arabic and Darija cues and city aliases. This is useful for supported requests such as a Casablanca PFE stage, but it is not a comprehensive multilingual understanding benchmark. Cross-language embeddings and broader skill taxonomies need held-out evaluation before adoption.

## Measurement and reliability

**Ranking metrics.** Precision@K is the share of the top K jobs judged relevant. Recall@K is the share of all labeled relevant jobs that appear in those K. Mean reciprocal rank rewards placing the first relevant job early. nDCG rewards a good order across multiple relevance grades. The prior five-query set gave identical quality metrics to all tested rankers, so it cannot support an improvement claim.

**Ablation.** Disable one component at a time on the same held-out queries: for example BM25, embeddings, structured filters or reranking. Compare quality, hard-constraint violations and latency. V3 has an initial ranker comparison but no rigorous agentic ablation study or confidence intervals yet.

**Observability and limits.** V3 records ingestion runs, source counts, rejected rows, source freshness and graph node traces. The assistant reports provider failure while retaining local results. It lacks production consumer-lag export, broad provider circuit breakers, load-test latency percentiles and large-scale deployment evidence. CI runs backend tests, a frontend build and Spark tests; local Docker is needed for Kafka, dbt and Airflow integration.
