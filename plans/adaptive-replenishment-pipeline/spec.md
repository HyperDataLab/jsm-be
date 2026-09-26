# Spec: Adaptive On-Demand Replenishment Pipeline

**Feature Slug:** `adaptive-replenishment-pipeline`  
**Target Components:**
- `app/pipeline/runner.py` (Main orchestration loop)
- `app/pipeline/stages/harvester.py` (Stateful / Paged harvesting by slice)
- `app/modules/journals/models.py` (Job status & warning notes)

## 1. Overview & Business Objective
When an analysis job targets $N$ articles (e.g., $N=300$), failures during Fetching (404/paywall), Parsing (GROBID timeout/invalid PDF), or Normalization currently leave the job under-filled (e.g. 148 / 300).
This feature enables the pipeline runner to continuously harvest and process substitute articles on-demand in batches until exactly $N$ clean, normalized articles are produced (or a safety circuit breaker is tripped), with zero wasteful upfront over-fetching.

## 2. User Stories & Acceptance Criteria

### [P1] On-Demand Batch Replenishment Loop
- **Given** an `AnalysisJob` with `target_articles = N` (e.g. 300) and `PIPELINE_CHUNK_SIZE = S` (e.g. 30),
- **When** the pipeline runner starts,
- **Then**:
  1. It tracks `clean_count` (articles reaching `NORMALIZED` status) and `total_attempted`.
  2. In each iteration:
     - Determines `needed = min(S, N - clean_count)`.
     - Harvests `needed` new unique articles from OpenAlex (incrementing page as needed, tracking `seen_dois`).
     - Passes this batch through Fetcher (MinIO), Parser (GROBID), and Normalizer.
     - Updates `clean_count += newly_normalized`.
  3. The loop terminates immediately when `clean_count >= N`.

### [P1] Safety Circuit Breakers & Termination Guards
- **Circuit Breaker 1: Success Goal:**
  - When `clean_count >= N`: Mark job `COMPLETED`, progress `100.0%`, trigger raw file cleanup.
- **Circuit Breaker 2: Source Exhaustion:**
  - If OpenAlex returns no more articles or page limit is reached without meeting $N$:
    - Stop the loop safely.
    - Set job status to `COMPLETED` (or `COMPLETED_PARTIAL`), record warning note: `"Tạp chí chỉ có {clean_count} bài đạt chuẩn trong phạm vi tìm kiếm khả dụng."`.
- **Circuit Breaker 3: Consecutive Failure Breaker:**
  - Track consecutive failed articles across all stages.
  - If 15 consecutive articles fail 100%:
    - Abort pipeline immediately.
    - Set job status to `FAILED` with message `"Ngắt mạch bảo vệ: 15 bài liên tiếp bị lỗi, kiểm tra GROBID hoặc kết nối mạng."`.
- **Circuit Breaker 4: Max Budget Ceiling:**
  - If `total_attempted >= N * 2` (e.g. 600 attempted for a 300 target):
    - Abort replenishment to prevent infinite resource drain.
    - Mark job `COMPLETED` with note `"Đạt giới hạn thử tối đa ({total_attempted} bài), hoàn tất {clean_count} bài sạch."`.

### [P2] Progress & Monitoring Transparency
- **Given** an ongoing job,
- **Then**:
  - `job.progress` is calculated as `min(100.0, round((clean_count / N) * 100, 1))`.
  - `job.current_step` reflects active batch status (e.g. `"BATCH_3_NORMALIZING (48/300 bài sạch)"`).
  - Failed articles remain visible in `JobArticle` with status `FAILED` and error reasons.

## 3. Measurable Success Criteria
1. For any journal with sufficient articles, final `normalized_articles` count EQUALS `target_articles` (e.g. exactly 300).
2. Upfront harvested count is never more than 1 batch ahead of current need (no pre-fetching 600 articles).
3. 15 consecutive failures cleanly trip the breaker in under 1 second without hanging.
4. Existing tests pass and `pytest tests/` succeeds.
