# Spec: Seed 900 Open Access Articles for Model Training
**Date:** 2026-09-23  
**Status:** Ready

## Problem Statement
Mô hình huấn luyện NLP/Style Miner (Member 3) cần một bộ dữ liệu phong phú gồm khoảng 900 bài báo khoa học chất lượng cao từ các tạp chí uy tín. Quy trình cần được tự động hóa hoàn toàn bằng script, tải toàn văn thuần Open Access, lưu trữ tệp gốc vĩnh viễn trong Object Storage MinIO và chuẩn hóa cấu trúc dữ liệu (`NormalizedArticle`) trong PostgreSQL.

## User Stories

### [P1] MVP
- **US-01 (Dataset Generation & Normalization)**: Là Kỹ sư NLP/ML, tôi cần 900 bài báo đã qua làm sạch và chuẩn hóa cấu trúc (`NormalizedArticle`) từ 5 tạp chí thuần Open Access khác nhau (mỗi tạp chí ~180 bài) được lưu trong PostgreSQL để nạp vào pipeline huấn luyện mô hình.
  - *Accepted when*: Bảng `job_articles` có 900 bài báo ở trạng thái `NORMALIZED`, đầy đủ các trường `doi`, `title`, `year`, `sections` sạch không chứa rác trích dẫn.
- **US-02 (Permanent MinIO Raw File Storage)**: Là Quản trị viên/Kỹ sư dữ liệu, tôi muốn toàn bộ 900 file thô (`.xml` hoặc `.pdf`) được lưu trữ vĩnh viễn trong MinIO tại bucket `jsm-articles/raw/{journal_id}/` mà không bị tự động xóa sau khi parse.
  - *Accepted when*: Cờ `AUTO_CLEANUP_RAW_FILES` được thiết lập `false` và các tệp tồn tại nguyên vẹn trong MinIO sau khi pipeline hoàn tất.
- **US-03 (Automated CLI Seeding Script)**: Là Kỹ sư vận hành, tôi cần một script Python CLI tự động (`seed_training_data.py`) để khởi tạo cấu hình, chạy pipeline cho 5 tạp chí và in tiến độ realtime.
  - *Accepted when*: Chạy lệnh `python -m app.scripts.seed_training_data` thực hiện trọn vẹn từ khâu tạo journal, cấu hình 180 bài, kích hoạt job, chạy 4 stage pipeline đến khi hoàn tất.

### [P2] Nice-to-have
- **US-04 (GROBID Container Integration)**: Hỗ trợ container GROBID (`grobid:8070`) hoạt động ổn định trong mạng Docker để chuyển đổi các bài báo PDF sang TEI-XML khi không có bản JATS XML trực tiếp.
  - *Accepted when*: Container `jsm_grobid` phản hồi HTTP 200 tại cổng 8070, các bài báo dạng PDF được parse thành công không báo lỗi hostname.

### [P3] Out-of-scope
- Huấn luyện mô hình NLP trực tiếp (thuộc phạm vi Member 3).
- Cào các bài báo thuộc tạp chí có tường phí (paywall).

## Functional Requirements
- **FR-01**: Cấu hình và kích hoạt container GROBID (`grobid/grobid:0.8.1`) trong `docker-compose.yml` để sẵn sàng phân tích PDF.
- **FR-02**: Đảm bảo `AUTO_CLEANUP_RAW_FILES: bool = False` có hiệu lực trong cấu hình `app/core/config.py` và môi trường docker worker.
- **FR-03**: Xác định danh sách 5 tạp chí thuần Open Access chuẩn:
  1. PLOS ONE (`ISSN: 1932-6203`)
  2. PeerJ Computer Science (`ISSN: 2376-5992`)
  3. BMC Bioinformatics (`ISSN: 1471-2105`)
  4. Frontiers in Artificial Intelligence (`ISSN: 2624-8212`)
  5. Scientific Reports (`ISSN: 2045-2322`)
- **FR-04**: Viết script tự động `app/scripts/seed_training_data.py`:
  - Tìm kiếm và import thông tin tạp chí từ OpenAlex API nếu chưa tồn tại.
  - Tạo cấu hình `JournalConfiguration` với `max_articles_to_harvest = 180` và khoảng năm 2022–2024.
  - Tạo `AnalysisJob` và chạy pipeline qua `run_pipeline_for_job`.
  - In tiến độ từng stage (Harvester -> Fetcher -> Parser -> Normalizer).
- **FR-05**: Lưu trữ toàn bộ tệp thô vào MinIO bucket `jsm-articles` với checksum SHA-256 xác thực toàn vẹn.

## Non-Functional Requirements
- **NFR-01 (Reliability)**: Xử lý ngoại lệ mạng an toàn, tự động bỏ qua bài lỗi hoặc retry, đảm bảo một bài lỗi không làm gián đoạn toàn bộ batch 180 bài.
- **NFR-02 (Data Integrity)**: Dữ liệu `NormalizedArticle` phải có ít nhất tiêu đề, năm, danh sách các sections và độ dài văn bản hợp lệ.

## Success Criteria
- [ ] Container GROBID chạy thành công trong Docker (`docker ps` hiển thị `jsm_grobid`).
- [ ] Cờ `AUTO_CLEANUP_RAW_FILES=false` được áp dụng thành công.
- [ ] Script `seed_training_data.py` thực thi thành công cho cả 5 tạp chí.
- [ ] MinIO bucket `jsm-articles` lưu trữ tệp thô của các bài báo.
- [ ] PostgreSQL lưu trữ thành công các bài báo với `status = 'NORMALIZED'`.

## Out of Scope
- Viết code huấn luyện mô hình ML/NLP.
- Can thiệp vào các tạp chí có thu phí (Closed Access).

## Assumptions
- Kết nối Internet ổn định để tải metadata từ OpenAlex và tệp bài báo từ các máy chủ OA.
- Máy chủ có đủ dung lượng ổ cứng để lưu trữ khoảng 900 tệp thô (khoảng 1GB - 3GB) trên MinIO.
