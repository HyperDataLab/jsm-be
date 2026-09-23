# Phase 02: Seeding Automation Script Implementation

## Canonical Phase ID: `phase-02-seeding-script-implementation`
**Status:** completed  
**Priority:** P1  
**Covers stories:** US-01, US-03

## Mục tiêu
Xây dựng script Python CLI `app/scripts/seed_training_data.py` tự động hóa toàn bộ quy trình: nhập thông tin 5 tạp chí Open Access, tạo cấu hình 180 bài/tạp chí, khởi tạo AnalysisJob, gọi pipeline xử lý trực tiếp và hiển thị tiến độ realtime.

## Nhiệm vụ cụ thể (Tasks)
1. Tạo thư mục `app/scripts` nếu chưa có.
2. Định nghĩa danh sách 5 tạp chí thuần Open Access kèm định danh OpenAlex / ISSN:
   - PLOS ONE (`ISSN: 1932-6203`)
   - PeerJ Computer Science (`ISSN: 2376-5992`)
   - BMC Bioinformatics (`ISSN: 1471-2105`)
   - Frontiers in Artificial Intelligence (`ISSN: 2624-8212`)
   - Scientific Reports (`ISSN: 2045-2322`)
3. Viết hàm tự động đồng bộ/nhập tạp chí từ OpenAlex API vào bảng `journals`.
4. Viết hàm tạo cấu hình `JournalConfiguration` (`target_articles = 180`, `year_from = 2022`, `year_to = 2024`, `domain` tương ứng).
5. Viết hàm tạo `AnalysisJob` và chạy `run_pipeline_for_job` cho từng tạp chí với cơ chế try/except và ghi log chi tiết.
6. Thêm CLI args (cho phép tùy chọn chạy thử 1 tạp chí test hoặc chạy trọn gói cả 5 tạp chí).

## Files affected
- `app/scripts/seed_training_data.py` (File mới)

## Dependencies
- Phụ thuộc vào Phase 01.

## Tests & Acceptance Criteria
- Chạy thử script với cờ `--dry-run` hoặc `--test` thành công, không gặp lỗi import hay syntax.
- Script tự động tạo đủ cấu hình và job trong PostgreSQL.

## Risks & Notes
- Đảm bảo script có thể chạy độc lập cả từ máy host (`python -m app.scripts...`) lẫn từ bên trong container (`docker exec jsm_worker python -m app.scripts...`).
