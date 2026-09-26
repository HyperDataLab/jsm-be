# Phase 02: Adaptive Replenishment Loop & Circuit Breakers in Runner

**Objective:** Refactor `app/pipeline/runner.py` from a static sequential chunk list to an adaptive on-demand loop that harvests and processes batches until `clean_count >= target_articles`, enforcing circuit breakers for consecutive errors, budget cap, and source exhaustion.

## Tasks
1. In `app/pipeline/runner.py`:
   - Initialize `clean_count = 0`, `total_attempted = 0`, `consecutive_errors = 0`, `seen_dois = set()`, and `openalex_page = 1`.
   - Calculate `target_count = job.configuration.target_articles`.
   - Run `while clean_count < target_count and total_attempted < target_count * 2:`:
     - Check job cancellation.
     - Compute `needed = min(chunk_size, target_count - clean_count)`.
     - Call `HarvesterStage.harvest_batch(...)` to get current batch.
     - If batch is empty (source exhausted): Break cleanly and mark job completed with note.
     - Process batch through `FetcherStage` -> `ParserStage` -> `NormalizerStage`.
     - Update `clean_count` with count of articles successfully normalized in this batch.
     - Track `consecutive_errors`: If an article succeeds, reset to 0; if it fails, increment. If `consecutive_errors >= 15`: Trip circuit breaker, abort job with `FAILED` status and explicit error message.
     - Update `job.progress = round((clean_count / target_count) * 100.0, 1)` and commit.
2. Finalize job:
   - If `clean_count >= target_count`: Status `COMPLETED`, progress `100.0%`.
   - If stopped due to exhaustion or budget cap: Status `COMPLETED` with explanatory note in job log/notes.
   - Run MinIO zero-disk cleanup if enabled.

## Acceptance Criteria
- Runner terminates as soon as `clean_count >= target_articles`.
- 15 consecutive errors immediately stop the job with `FAILED` status.
- Zero extra articles harvested after target is satisfied.
