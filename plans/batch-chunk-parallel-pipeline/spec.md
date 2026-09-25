# Spec: Batch / Chunk Parallel Pipeline Architecture

**Date:** 2026-09-26  
**Status:** Ready for Planning  
**Target Module:** `jsm-be` (FastAPI Data Pipeline & Celery/Runner)  
**Slug:** `batch-chunk-parallel-pipeline`

---

## 1. Problem Statement

The current data pipeline processes journal mining sequentially:
- A job of 300 articles downloads PDFs, parses GROBID TEI-XML, and normalizes sentences in a single-threaded loop.
- Processing takes 15–25 minutes per journal.
- Progress updates are coarse-grained; users see no normalized articles in the database until the entire job concludes.
- An individual transient failure or slow download stalls the entire runner.

This spec defines a **Hybrid Batch/Chunk + Concurrency Pipeline**:
1. Dividing 300 articles into micro-batches of 25–30 articles.
2. Executing Fetch and Parse with a concurrent thread pool of 5 workers per chunk.
3. Incrementally saving normalized articles to Postgres and committing progress metrics after every chunk.
4. Aggregating the final Member 3 NLP Style Profile upon completion.

---

## 2. User Stories

- **[P1] As a Researcher, I want the mining of 300 articles to complete in under 5 minutes** instead of 20 minutes, so that I can analyze journals without long waiting periods.
  - *Acceptance Criteria:*
    - Pipeline processes a 300-article job in $\le 5$ minutes on standard network (4–6x speedup).
    - `FetcherStage` downloads and parses files concurrently with `max_workers = 5`.

- **[P1] As a User, I want to see live progress and processed articles increase incrementally** so that I know the system is actively working and can inspect early articles immediately.
  - *Acceptance Criteria:*
    - Pipeline processes articles in chunks of 30.
    - Each chunk writes `NormalizedArticle` records to DB and updates `job.progress` and `job.processed_articles`.
    - Polling endpoint `/api/admin/analysis-jobs/{id}` returns updated metrics after each chunk finishes ($\approx 20\text{s}$).

- **[P1] As a Developer, I want single-article failures to be isolated within their chunk** without terminating the job or interrupting other articles.
  - *Acceptance Criteria:*
    - Failed articles are marked `FAILED` with specific `error_message`.
    - Remaining articles in the chunk and subsequent chunks continue executing normally.

---

## 3. Functional Requirements

### FR-01: Micro-Batch Chunking in `app/pipeline/runner.py`
- Define `CHUNK_SIZE = 30` (or configurable via `settings.PIPELINE_CHUNK_SIZE`).
- After `HarvesterStage` retrieves $N$ articles (e.g. 300):
  - Slice articles into chunks: `[articles[i:i+CHUNK_SIZE] for i in range(0, len(articles), CHUNK_SIZE)]`.
  - For each chunk:
    - Run concurrent `FetcherStage.run_chunk(db, job, chunk_articles, max_workers=5)`.
    - Run `ParserStage.run_chunk(db, job, chunk_articles)`.
    - Run `NormalizerStage.run_chunk(db, job, chunk_articles)`.
    - Commit session and update `job.processed_articles` and `job.progress`.

### FR-02: Concurrent Fetcher & GROBID Parser
- Refactor `FetcherStage`:
  - Worker function `_fetch_single_article(client, article, headers)` returning result.
  - Use `concurrent.futures.ThreadPoolExecutor(max_workers=5)` to run download + GROBID parsing in parallel.
  - Ensure thread safety for database session (each worker works on in-memory bytes; DB update happens in batch or per worker).

### FR-03: Incremental State & Metrics Reporting
- `job.processed_articles` reflects actual count of completed articles after each chunk.
- `job.progress` calculates `((chunk_idx + 1) / total_chunks) * 90.0` (with final 10% reserved for Style Profile).
- Trigger Member 3 NLP Style Profile calculation at the end of all chunks.

---

## 4. Non-Functional Requirements

- **Resource Safety:** Limit parallel workers to 5 to protect GROBID memory limits (2GB RAM) and avoid host rate-limiting.
- **Data Integrity:** All normalized sentences, sections, and metadata match existing `NormalizedArticle` schema with zero regression.
- **Idempotency:** Re-running or retrying failed articles reuses existing chunking logic without duplicating articles.
