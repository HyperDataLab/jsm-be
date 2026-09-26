# Phase 01: Paged Slice Harvesting in HarvesterStage

**Objective:** Enable `HarvesterStage` to harvest an incremental slice of articles on-demand (`needed` count) rather than fetching all target articles upfront, returning the harvested `JobArticle` records, updated `seen_dois`, and the next page cursor.

## Tasks
1. In `app/pipeline/stages/harvester.py`, add `harvest_batch(db, job, needed, seen_dois, start_page=1) -> tuple[list[JobArticle], set[str], int]`.
2. Ensure it paginates OpenAlex starting from `start_page`, checks `seen_dois`, filters non-research papers, and stops as soon as `len(batch) >= needed` or OpenAlex returns no further results.
3. Return the newly created `JobArticle` objects, updated `seen_dois`, and the next `page` cursor to resume from on subsequent iterations.
4. Keep the original `HarvesterStage.run` backward-compatible for existing tests or direct invocations.

## Acceptance Criteria
- Calling `harvest_batch` with `needed=30` fetches at most 30 articles and stops immediately.
- `seen_dois` prevents re-inserting duplicate DOIs.
- Returns `(articles, seen_dois, next_page)`.
