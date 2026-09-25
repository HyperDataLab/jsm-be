# Phase 01: Concurrent Fetcher with ThreadPoolExecutor

**File:** `phase-01-concurrent-fetcher.md`  
**Stories Covered:** P1 (Spec FR-02)  
**Priority:** P1  

---

## 1. Objective
Refactor `FetcherStage` in `app/pipeline/stages/fetcher.py` to support parallel downloads and GROBID parsing via `concurrent.futures.ThreadPoolExecutor(max_workers=5)`. Ensure thread safety by having worker threads return pure data results and updating the database session cleanly in the main thread.

---

## 2. File Modifications

### `app/pipeline/stages/fetcher.py`
- Extract worker logic into `_fetch_single_article(article_data: dict, headers: dict) -> dict`:
  - `article_data`: contains `id`, `doi`, `oa_url`, `journal_id`.
  - Performs URL download, landing page HTML extraction (`citation_pdf_url`, `citation_xml_url`), bot challenge detection (`_is_bot_interstitial`), Europe PMC fallback, and GROBID conversion.
  - Uploads raw XML to MinIO raw storage (`raw/{journal_id}/{doi_slug}.xml`).
  - Returns result dictionary with status (`FETCHED` or `FAILED`), `raw_storage_path`, `checksum`, or `error_message`.
- In `FetcherStage.run(cls, db: Session, job: AnalysisJob, articles: list[JobArticle] | None = None, max_workers: int = 5) -> int`:
  - If `articles` is None: query `JobArticle` with status `HARVESTED`.
  - If empty: return 0.
  - Submit tasks to `ThreadPoolExecutor(max_workers=max_workers)`.
  - Collect results as completed and apply updates to `db`:
    - `article.status = result['status']`
    - `article.raw_storage_path = result.get('raw_storage_path')`
    - `article.checksum = result.get('checksum')`
    - `article.error_message = result.get('error_message')`
  - Commit DB session.
  - Return number of successfully fetched articles.

---

## 3. Verification Criteria
- `python -m pytest tests/` or script test passes without exceptions.
- Multiple articles are fetched in parallel without race conditions or database locking.
