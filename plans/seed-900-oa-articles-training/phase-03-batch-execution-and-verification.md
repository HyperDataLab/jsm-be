# Phase 03: Batch Execution & Dataset Verification

## Canonical Phase ID: `phase-03-batch-execution-and-verification`
**Status:** not_started  
**Priority:** P1  
**Covers stories:** US-01, US-02

## Mục tiêu
Thực thi thu thập toàn bộ dữ liệu 900 bài báo từ 5 tạp chí Open Access thông qua script tự động, kiểm tra dữ liệu được chuẩn hóa trong cơ sở dữ liệu PostgreSQL và đảm bảo toàn bộ tệp thô (PDF, XML) được lưu trữ đầy đủ trong MinIO bucket `jsm-articles`.

## Nhiệm vụ cụ thể (Tasks)
1. Kích hoạt batch processing cho 5 tạp chí thông qua `docker exec jsm_worker python -m app.scripts.seed_training_data`.
2. Theo dõi tiến trình qua log của các stage: Harvester -> Fetcher -> Parser -> Normalizer.
3. Kiểm tra số lượng và tính hợp lệ của các bản ghi trong bảng `job_articles` và `normalized_articles` (mục tiêu ~900 bài báo).
4. Kiểm tra MinIO bucket `jsm-articles` để xác nhận các tệp thô (`raw/{journal_id}/...`) không bị xóa và được bảo lưu đầy đủ.
5. Tổng hợp báo cáo kết quả và hướng dẫn sử dụng dataset cho Member 3 (huấn luyện model Style Miner).

## Files affected
- Không sửa đổi mã nguồn.
- Kiểm tra dữ liệu trong MinIO và PostgreSQL.

## Dependencies
- Phụ thuộc vào Phase 01 và Phase 02.

## Tests & Acceptance Criteria
- Cả 5 AnalysisJob đều chuyển sang trạng thái hoàn thành (`COMPLETED` hoặc `READY_FOR_EXTRACTION`).
- Tổng số bài báo đạt trạng thái `NORMALIZED` trong PostgreSQL đạt ~900 bài.
- MinIO bucket `jsm-articles` chứa hàng trăm tệp `.xml` / `.pdf` thô trong prefix `raw/`.
- Không có lỗi nghiêm trọng gây sập pipeline.

## Risks & Notes
- Tốc độ tải về phụ thuộc vào băng thông và giới hạn tốc độ (rate limit) từ các publisher (như Europe PMC, Springer, Frontiers). Script có timeout và retry hợp lý.
