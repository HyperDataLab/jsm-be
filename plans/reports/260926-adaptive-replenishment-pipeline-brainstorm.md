# Brainstorm: Adaptive On-Demand Replenishment Pipeline (Zero-Waste Article Substitution)

**Date:** 2026-09-26

## Ideas Explored
1. **Upfront Over-Harvesting Buffer (Dismissed):**
   - Harvest 400–600 articles upfront to ensure 300 succeed.
   - *Downside:* Highly wasteful of MinIO storage, OpenAlex API rate limits, and network bandwidth if error rate is low. Rejected by user.
2. **Two-Phase Replenish (Phase 1 Main + Phase 2 Gap Fill):**
   - Harvest 300, run all stages. If 103 fail, trigger a second harvest of 103 articles.
   - *Downside:* Coarse-grained, requires waiting for all 300 articles to finish before filling gaps; if Phase 2 also fails some, may need Phase 3.
3. **Adaptive On-Demand Streaming / Batch Loop (Selected):**
   - Process in agile batches of 25–30 articles (`PIPELINE_CHUNK_SIZE`).
   - In each batch: Harvest needed slice from OpenAlex (starting from last page) → Fetch (MinIO) → Parse (GROBID) → Normalize.
   - Increment `clean_articles_count`. If `clean_articles_count < target_articles`, calculate `gap = target_articles - clean_articles_count` and fetch only what is needed for the next batch.
   - Terminate immediately the moment `clean_articles_count >= target_articles`.

## User's Direction & Safety Guards
- **Zero-Waste Dynamic Replenishment:** Do NOT fetch extra in advance. Replace failed articles on the fly until the exact requested target is met.
- **Circuit Breakers & Termination Guards:**
  1. **Success Goal Met:** `clean_articles_count >= target_articles` ➔ STOP immediately.
  2. **Source Exhaustion:** OpenAlex returns empty results or no more unique DOIs ➔ STOP cleanly with warning status `COMPLETED_PARTIAL` and explicit note.
  3. **Consecutive Failure Breaker:** If 15 consecutive articles fail across stages ➔ STOP immediately and mark job `FAILED` to prevent thrashing dead external services (GROBID down / IP block).
  4. **Max Budget Cap:** Cumulative attempts cannot exceed `target_articles * 2` (e.g., max 600 attempted for a 300 target).

## Open Questions & Considerations
- Progress reporting: Job progress updates dynamically based on `(clean_count / target_count) * 100%`.
- Database tracking: Failed `JobArticle` records remain with status `FAILED` and error reasons, providing full auditability in the Admin Job Monitor.

## Risks
- **OpenAlex Pagination Overlaps:** Must maintain a persistent `seen_dois` set across batches in the job session to prevent re-harvesting duplicate papers.
