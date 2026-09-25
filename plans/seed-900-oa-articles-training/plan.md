# Plan: Seed 900 Open Access Articles for Model Training

Mode: auto
Risk: normal — script automation and batch data processing, zero schema changes

## Architecture & Workflow Overview
Quy trình tự động hóa sẽ lấy dữ liệu từ 5 tạp chí thuần Open Access thông qua OpenAlex API, tạo cấu hình chuẩn ($180$ bài/tạp chí), chạy 4 stage của pipeline dữ liệu (Harvester $\rightarrow$ Fetcher $\rightarrow$ Parser $\rightarrow$ Normalizer), lưu trữ toàn bộ file gốc trong Object Storage MinIO (`AUTO_CLEANUP_RAW_FILES = false`) và lưu trữ dữ liệu cấu trúc sạch (`NormalizedArticle`) trong PostgreSQL phục vụ huấn luyện mô hình NLP trích xuất phong cách (Style Miner).

```
[ seed_training_data.py ]
         │
         ├──> [ 1. OpenAlex API ] ──────────> Lấy metadata 5 tạp chí OA & 180 bài mỗi tạp chí
         │
         ├──> [ 2. Database (PostgreSQL) ] ──> Lưu Journal, JournalConfiguration, AnalysisJob, JobArticles
         │
         ├──> [ 3. Fetcher Stage ] ─────────> Tải toàn văn XML / PDF trực tiếp
         │           │
         │           ├──> [ MinIO (jsm-articles) ] ──> Lưu trữ raw file vĩnh viễn (no cleanup)
         │           └──> [ GROBID (port 8070) ]   ──> Chuyển đổi PDF sang TEI-XML khi cần
         │
         ├──> [ 4. Parser Stage ] ──────────> Trích xuất tiêu đề, abstract, sections
         │
         └──> [ 5. Normalizer Stage ] ──────> Chuẩn hóa schema NormalizedArticle trong PostgreSQL
```

## User Stories & Priority Mapping
- **US-01 [P1] (Dataset Generation & Normalization)**: Covered in Phase 2 & Phase 3
- **US-02 [P1] (Permanent MinIO Raw File Storage)**: Covered in Phase 1 & Phase 3
- **US-03 [P1] (Automated CLI Seeding Script)**: Covered in Phase 2
- **US-04 [P2] (GROBID Container Integration)**: Covered in Phase 1

## Phase Structure
1. `phase-01-environment-and-grobid-setup.md` — Xác thực môi trường: GROBID container hoạt động và cấu hình lưu trữ MinIO không tự xóa.
2. `phase-02-seeding-script-implementation.md` — Xây dựng script Python CLI `app/scripts/seed_training_data.py` tự động hóa toàn bộ quy trình.
3. `phase-03-batch-execution-and-verification.md` — Chạy script thu thập 900 bài báo và xác thực dữ liệu trong MinIO và PostgreSQL.

## Phase Progress
- [ ] Phase 1: `phase-01-environment-and-grobid-setup.md`
- [ ] Phase 2: `phase-02-seeding-script-implementation.md`
- [ ] Phase 3: `phase-03-batch-execution-and-verification.md`

## Session Notes
<!-- Updated by cook automatically — do not edit manually -->

**Last active:** 2026-09-23 17:23
**Phase in progress:** phase-01-environment-and-grobid-setup
**Status:** Plan created. Ready to proceed.

### Decisions made this session
- Chọn 5 tạp chí thuần Open Access: PLOS ONE, PeerJ Computer Science, BMC Bioinformatics, Frontiers in Artificial Intelligence, Scientific Reports.
- Đặt mục tiêu 180 bài / tạp chí = 900 bài tổng cộng.
- Kích hoạt container GROBID để phân tích PDF fallback.
- Tắt cờ `AUTO_CLEANUP_RAW_FILES` để MinIO giữ toàn bộ tệp thô phục vụ training.

### Next immediate action
Triển khai Phase 01: Kiểm tra kết nối GROBID và xác thực cờ lưu trữ MinIO.
