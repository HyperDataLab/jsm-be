# Plan: Batch / Chunk Parallel Pipeline Architecture

**Date:** 2026-09-26  
**Mode:** --fast  
Risk: normal — Backend pipeline performance refactoring with ThreadPoolExecutor concurrency, no database schema breaking changes.

---

## Architecture Overview

```text
┌────────────────────────────────────────────────────────────────────────┐
│ HarvesterStage: Harvests 300 metadata records from OpenAlex            │
└──────────────────────────────────┬─────────────────────────────────────┘
                                   │
                                   ▼
        ┌───────────────────────────────────────────────────────┐
        │ Slices 300 articles into 10 Chunks (30 articles each) │
        └──────────────────────────┬────────────────────────────┘
                                   │
    ┌──────────────────────────────┴──────────────────────────────┐
    │ Loop through each Chunk (Chunk 1 to 10)                     │
    │                                                             │
    │  1. FetcherStage (ThreadPoolExecutor max_workers=5):        │
    │     - Concurrent download & GROBID PDF-to-TEI conversion    │
    │     - MinIO XML raw storage upload                          │
    │                                                             │
    │  2. ParserStage (Chunk-aware):                              │
    │     - Parse TEI/JATS XML sections                           │
    │                                                             │
    │  3. NormalizerStage (Chunk-aware):                          │
    │     - Sentence segmentation & section normalization         │
    │     - Insert into NormalizedArticle                         │
    │                                                             │
    │  4. Incremental Progress Commit:                            │
    │     - Update job.processed_articles & job.progress          │
    │     - Frontend Poller receives dynamic live updates         │
    └──────────────────────────────┬──────────────────────────────┘
                                   │
                                   ▼
┌────────────────────────────────────────────────────────────────────────┐
│ Final Step: Aggregate & compute Member 3 NLP Style Profile             │
└────────────────────────────────────────────────────────────────────────┘
```

---

## Phases Overview

| Phase | Filename | Objective | Key Deliverables | Status |
| :--- | :--- | :--- | :--- | :--- |
| **01** | `phase-01-concurrent-fetcher.md` | Concurrent Fetcher with ThreadPoolExecutor | Refactor `FetcherStage` with `max_workers=5` concurrency for PDF download, bot checks, and GROBID parsing | `[x] Completed` |
| **02** | `phase-02-chunked-pipeline-runner.md` | Chunk-Based Runner & Incremental State | Update `runner.py`, `parser.py`, and `normalizer.py` to process chunks of 30 and commit progress incrementally | `[x] Completed` |
| **03** | `phase-03-pipeline-verification.md` | Pipeline Verification & Benchmark | Run pytest test suite and benchmark chunk processing speed and thread safety | `[x] Completed` |

---

## Dependencies & Environment

- Concurrency: `concurrent.futures.ThreadPoolExecutor`
- HTTP Client: `httpx.Client(timeout=30.0)`
- Target Module: `app.pipeline`
- Verification: `pytest tests/`

---

## Session Notes
<!-- Updated by cook automatically — do not edit manually -->

**Last active:** 2026-09-26 02:57  
**Phase in progress:** All phases completed  
**Status:** All 3 phases implemented and verified. 20/20 tests passing in 2.78s. Worker restarted and ready.
