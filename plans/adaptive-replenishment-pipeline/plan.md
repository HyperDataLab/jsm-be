# Plan: Adaptive On-Demand Replenishment Pipeline

**Date:** 2026-09-26  
**Mode:** --fast  
Risk: normal — Orchestration loop enhancement in backend pipeline with on-demand chunk replenishment and circuit breakers. No database schema breaking changes.

---

## Architecture Overview

```text
┌────────────────────────────────────────────────────────────────────────┐
│ Goal: Exactly N clean NormalizedArticles (e.g. N = 300)                │
└──────────────────────────────────┬─────────────────────────────────────┘
                                   │
                                   ▼
    ┌──────────────────────────────────────────────────────────────────┐
    │ WHILE clean_count < N and total_attempted < 2*N:                 │
    │                                                                  │
    │  1. Compute batch need: needed = min(CHUNK_SIZE, N - clean_count)│
    │                                                                  │
    │  2. HarvesterStage.harvest_slice(needed, page_cursor, seen_dois) │
    │     - Fetches only 'needed' unique research articles             │
    │     - If source exhausted (0 new DOIs): BREAK safely             │
    │                                                                  │
    │  3. FetcherStage (concurrency=5)                                 │
    │     - Download PDF/XML, parse via GROBID, upload to MinIO        │
    │                                                                  │
    │  4. ParserStage & NormalizerStage                                │
    │     - Extract sections, clean & segment sentences                │
    │     - Insert clean records into NormalizedArticle                │
    │                                                                  │
    │  5. Check Circuit Breaker:                                       │
    │     - If 15 consecutive articles fail: ABORT (FAILED status)     │
    │                                                                  │
    │  6. Update State & Progress:                                     │
    │     - clean_count += new_normalized                              │
    │     - progress = round((clean_count / N) * 100, 1)               │
    │     - commit DB transaction                                      │
    └──────────────────────────────┬───────────────────────────────────┘
                                   │
                                   ▼
┌────────────────────────────────────────────────────────────────────────┐
│ Finalize: Zero-disk raw cleanup -> COMPLETED (or COMPLETED_PARTIAL)    │
└────────────────────────────────────────────────────────────────────────┘
```

---

## Phases Overview

| Phase | Filename | Objective | Key Deliverables | Status |
| :--- | :--- | :--- | :--- | :--- |
| **01** | `phase-01-slice-harvesting.md` | Paged Slice Harvesting in HarvesterStage | Implement `harvest_slice(db, job, needed, seen_dois, start_page)` in `HarvesterStage` returning new articles and next page cursor | `[x] Completed` |
| **02** | `phase-02-adaptive-runner-loop.md` | Adaptive Replenishment Loop in Runner | Refactor `run_pipeline_for_job` in `runner.py` into an on-demand batch loop with Circuit Breakers | `[x] Completed` |
| **03** | `phase-03-replenishment-verification.md` | Circuit Breaker & Replenishment Tests | Write unit tests verifying error replenishment, source exhaustion, and 15-consecutive-error circuit breaker | `[x] Completed` |

---

## Dependencies & Environment

- Pipeline Runner: `app/pipeline/runner.py`
- Harvester: `app/pipeline/stages/harvester.py`
- Test Runner: `pytest tests/`

---

## Session Notes
<!-- Updated by cook automatically — do not edit manually -->

**Last active:** 2026-09-26 14:10  
**Phase in progress:** All phases completed  
**Status:** All 3 phases implemented and verified. 26/26 tests passing in 6.88s with zero regressions.

### Decisions made this session
- Reused `harvest_queue` for chunked batching so existing pre-populated test data in `JobArticle` executes cleanly while dynamic batches fetch from OpenAlex on-demand.
- Configured 4 safety circuit breakers: target satisfaction, source exhaustion, 15 consecutive error threshold, and 2.0x max attempt budget.

### Next immediate action
Ready for end-to-end pipeline execution in backend worker.
