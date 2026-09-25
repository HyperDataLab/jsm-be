# Phase 02: Chunk-Based Runner & Incremental State

**File:** `phase-02-chunked-pipeline-runner.md`  
**Stories Covered:** P1 (Spec FR-01, FR-03)  
**Priority:** P1  

---

## 1. Objective
Enable micro-batch chunking across the entire pipeline:
1. Update `ParserStage.run` and `NormalizerStage.run` to accept an optional `articles: list[JobArticle] | None = None` parameter.
2. Refactor `run_pipeline_for_job` in `app/pipeline/runner.py` to divide harvested articles into chunks of 30, run `Fetch -> Parse -> Normalize -> Commit` on each chunk, and report incremental metrics and progress.

---

## 2. File Modifications

### `app/pipeline/stages/parser.py`
- Modify `run(cls, db: Session, job: AnalysisJob, articles: list[JobArticle] | None = None) -> int`:
  - If `articles` is provided: filter for items where `status == ArticleStatus.FETCHED`.
  - Else: query DB for all articles with `status == ArticleStatus.FETCHED`.
  - Parse XML and commit updates.

### `app/pipeline/stages/normalizer.py`
- Modify `run(cls, db: Session, job: AnalysisJob, articles: list[JobArticle] | None = None) -> int`:
  - If `articles` is provided: filter for items where `status == ArticleStatus.PARSED`.
  - Else: query DB for all articles with `status == ArticleStatus.PARSED`.
  - Segment sentences, classify sections, insert `NormalizedArticle`, and commit updates.

### `app/pipeline/runner.py`
- Define `CHUNK_SIZE = getattr(settings, "PIPELINE_CHUNK_SIZE", 30)`.
- In `run_pipeline_for_job(job_id_str: str)`:
  - Step 1: Run `HarvesterStage.run(db, job)`.
  - Fetch all harvested `JobArticle` records for this job.
  - Divide articles into chunks: `chunks = [all_articles[i:i + CHUNK_SIZE] for i in range(0, len(all_articles), CHUNK_SIZE)]`.
  - For each `chunk_idx, chunk in enumerate(chunks)`:
    - Run `FetcherStage.run(db, job, articles=chunk, max_workers=5)`
    - Run `ParserStage.run(db, job, articles=chunk)`
    - Run `NormalizerStage.run(db, job, articles=chunk)`
    - Calculate incremental progress:
      `job.progress = 10.0 + ((chunk_idx + 1) / total_chunks) * 80.0`
      `job.current_step = f"CHUNK_{chunk_idx + 1}/{total_chunks}"`
      `db.commit()`
  - After all chunks: compute/update Member 3 Style Profile, mark `JobStatus.COMPLETED`, `job.progress = 100.0`.

---

## 3. Verification Criteria
- Each chunk writes normalized articles to PostgreSQL independently.
- `job.processed_articles` and `job.progress` increase progressively during execution.
