# Specification: MinIO Decommission, GROBID to PyMuPDF4LLM & PostgreSQL to Firebase Firestore

**Status:** Proposed  
**Author:** AI Pair Programmer & Hyperdatalab Team  
**Date:** 2026-09-28  
**Scope:** Backend (`jsm-be`)  

---

## 1. Overview & Objectives

Bản đặc tả kỹ thuật này thiết lập kế hoạch chuyển đổi kiến trúc toàn diện cho backend `jsm-be`:
1. **Xóa sạch toàn bộ MinIO**: Do hệ thống đã chuyển sang Cloudinary hoàn tất, tiến hành loại bỏ toàn bộ dấu vết của MinIO (service container, volume, biến cấu hình môi trường, legacy attributes trong code).
2. **Thay thế GROBID bằng PyMuPDF4LLM + FastAPI Service**:
   - Thay thế container Java GROBID nặng nề bằng một microservice độc lập `services/pdf-parser/` chạy Python 3.12 + FastAPI + PyMuPDF4LLM.
   - Main backend kết nối tới `pdf-parser` thông qua internal HTTP endpoint `PDF_PARSER_URL=http://pdf-parser:8000` thông qua client trừu tượng `PdfParserClient`.
   - Cung cấp adapter chuyển đổi Markdown/text từ PyMuPDF4LLM sang cấu trúc `sections` chuẩn (`ParsedPaper`) để tương thích hoàn toàn với các stage tiếp theo (`ParserStage`, `NormalizerStage`, `NLP Style Miner`).
3. **Chuyển đổi Database từ PostgreSQL + pgAdmin sang Firebase Firestore**:
   - Thay thế PostgreSQL 15 bằng Firebase Firestore (Google Cloud NoSQL Document Store).
   - Loại bỏ container `pgadmin` do Firebase Console đã hỗ trợ quản trị và duyệt dữ liệu trực quan trên web.
   - Chuyển đổi các thực thể dữ liệu quan hệ (`users`, `journals`, `journal_configurations`, `analysis_jobs`, `job_articles`, `manuscript_evaluations`) sang Firestore collections và documents.

---

## 2. Architecture Comparison

### Before
```text
Client
  ↓
FastAPI Backend (jsm_api) ─── SQLAlchemy ORM ───> PostgreSQL (jsm_db) <── pgAdmin (jsm_pgadmin)
  │                      ─── MinIO S3 SDK   ───> MinIO (jsm_minio)
  └── HTTP /processFulltextDocument ─────────────> GROBID (jsm_grobid, Java CRF 2GB RAM)
```

### After
```text
Client
  ↓
FastAPI Backend (jsm_api) ─── Firebase Admin SDK ───> Firebase Firestore (Cloud NoSQL) [Firebase Console UI]
  │                      ─── Cloudinary SDK     ───> Cloudinary CDN (Raw PDF/XML)
  └── HTTP POST /parse   ───> PDF Parser Service (jsm_pdf_parser, FastAPI + PyMuPDF4LLM, ~100MB RAM)
```

---

## 3. User Stories & Acceptance Criteria

### US-01 [P1]: Dọn sạch MinIO hoàn toàn
- **As a** DevOps / Backend Engineer,
- **I want** to remove all MinIO services, volumes, and environment variables,
- **So that** the deployment footprint is lean and no legacy dependencies confuse developers.
- **Acceptance Criteria**:
  - `docker-compose.yml` không còn service `minio` và volume `minio_data`.
  - `.env` và `.env.example` không còn các biến `MINIO_*`.
  - `app/core/config.py` chỉ sử dụng các biến chuẩn hóa (`STORAGE_PREFIX`, `CLOUDINARY_*`), không còn `MINIO_*`.
  - Toàn bộ test suite pass 100%.

### US-02 [P1]: PyMuPDF4LLM FastAPI Service độc lập
- **As a** Data Pipeline Worker,
- **I want** a dedicated internal microservice running PyMuPDF4LLM behind a FastAPI wrapper,
- **So that** PDF extraction is fast, lightweight, and isolated from the core backend.
- **Acceptance Criteria**:
  - Thư mục `services/pdf-parser/` chứa đầy đủ `app/main.py`, `app/schemas.py`, `app/parser.py`, `requirements.txt`, `Dockerfile`, `.dockerignore`.
  - Expose `GET /health` trả về `{"status": "ok"}`.
  - Expose `POST /parse` nhận multipart form `file` (PDF), trả về JSON:
    ```json
    {
      "filename": "article.pdf",
      "markdown": "...",
      "pages": [{"page": 1, "text": "..."}],
      "metadata": {"title": "...", "page_count": 1}
    }
    ```
  - Tự động xóa file temporary trong mọi tình huống (kể cả khi raise exception).
  - Có service `pdf-parser` trong `docker-compose.yml` với healthcheck.

### US-03 [P1]: Refactor Backend Adapter (`PdfParserClient` & `ParserStage`)
- **As a** Pipeline Engine,
- **I want** to consume the `pdf-parser` service via an abstraction layer and adapt Markdown to structured sections,
- **So that** `FetcherStage` and `ParserStage` extract high-quality academic sections without GROBID.
- **Acceptance Criteria**:
  - `PdfParserClient` gọi `POST /parse` với timeout cấu hình qua `settings.PDF_PARSER_TIMEOUT`.
  - `MarkdownSectionParser` adapter phân tích heading Markdown (`#`, `##`, `###`) thành danh sách section `{"title": "...", "paragraphs": [...]}`.
  - Tự động tách phần `References` / `Bibliography`.
  - Xóa bỏ `GrobidClient` và container `jsm_grobid`.

### US-04 [P2]: Chuyển đổi Database sang Firebase Firestore & Gỡ bỏ pgAdmin
- **As a** System Architect,
- **I want** to persist application data in Firebase Firestore collections and remove PostgreSQL / pgAdmin,
- **So that** data management is cloud-native and managed directly via Firebase Console.
- **Acceptance Criteria**:
  - Khởi tạo kết nối qua Firebase Admin SDK (`firebase-admin`).
  - Chuyển đổi các schema của `users`, `journals`, `journal_configurations`, `analysis_jobs`, `job_articles`, `manuscript_evaluations` sang Firestore DAO/Repository layer.
  - Xóa service `db` (Postgres) và `pgadmin` khỏi `docker-compose.yml`.
  - Cập nhật `.env.example` với `FIREBASE_CREDENTIALS_PATH` / `FIREBASE_PROJECT_ID`.

---

## 4. Technical Specifications & API Contracts

### 4.1. PyMuPDF4LLM Service API
- **Endpoint**: `POST /parse`
- **Request**: `multipart/form-data` with field `file`
- **Response Schema** (`PdfParseResponse`):
  ```python
  class PageChunk(BaseModel):
      page: int
      text: str

  class PdfMetadata(BaseModel):
      title: str | None = None
      author: str | None = None
      page_count: int = 0

  class PdfParseResponse(BaseModel):
      filename: str
      markdown: str
      pages: list[PageChunk]
      metadata: PdfMetadata
  ```

### 4.2. Adapter Logic (`MarkdownSectionParser`)
- Tách khối Markdown theo Header regex: `r"^(#{1,3})\s+(.+)$"`
- Tiêu đề cấp 1/2 được chuẩn hóa thành `Section.title`.
- Các đoạn văn bản giữa các header được chia nhỏ thành danh sách `paragraphs`.
- Khối bắt đầu bằng `# References` hoặc `## References` được gắn nhãn riêng hoặc lọc tách.

### 4.3. Firestore Collections Schema Design
1. **`users` Collection**:
   - `id` (string/UUID): Document ID
   - `email`: string
   - `full_name`: string
   - `role`: "ADMIN" | "USER"
   - `is_active`: bool
   - `created_at`: timestamp
2. **`journals` Collection**:
   - `id`: Document ID
   - `openalex_id`, `title`, `issn_l`, `issns`, `publisher`, `homepage_url`, `works_count`, `cited_by_count`, `field`
3. **`journal_configurations` Collection**:
   - `id`: Document ID
   - `journal_id`: string (reference)
   - `domain`, `year_from`, `year_to`, `target_articles`, `is_active`
4. **`analysis_jobs` Collection**:
   - `id`: Document ID
   - `journal_id`: string
   - `configuration_id`: string
   - `status`: PENDING | RUNNING | COMPLETED | FAILED | CANCELLED
   - `progress`: float
   - `current_step`: string
   - `error_message`: string | null
5. **`job_articles` Collection**:
   - `id`: Document ID
   - `job_id`: string
   - `journal_id`: string
   - `doi`, `title`, `year`, `oa_url`, `status`, `raw_storage_path`, `checksum`, `parsed_data`, `normalized_data`
6. **`manuscript_evaluations` Collection**:
   - `id`: Document ID
   - `user_id`, `journal_id`, `file_name`, `overall_score`, `compatibility_level`, `recommendation`, `result_snapshot`

---

## 5. Migration Execution Strategy

1. **Phase 1: MinIO Cleanup**:
   - Xóa bỏ service `minio` và volume `minio_data` trong `docker-compose.yml`.
   - Dọn sạch biến `MINIO_*` trong `.env` và `app/core/config.py`.
2. **Phase 2: PyMuPDF4LLM FastAPI Service Scaffolding**:
   - Tạo thư mục `services/pdf-parser/`.
   - Viết `app/main.py`, `app/schemas.py`, `app/parser.py`, `requirements.txt`, `Dockerfile`.
   - Thêm service `pdf-parser` vào `docker-compose.yml`.
3. **Phase 3: Backend Client & Adapter Integration**:
   - Viết `app/pipeline/pdf_parser_client.py` và `app/pipeline/markdown_adapter.py`.
   - Cập nhật `app/pipeline/stages/fetcher.py` và `app/pipeline/stages/parser.py` dùng `pdf_parser_client`.
   - Xóa bỏ `app/pipeline/grobid_client.py`, service `grobid` trong `docker-compose.yml`, và config `GROBID_*`.
4. **Phase 4: Firebase Firestore Integration**:
   - Thêm `firebase-admin` vào `requirements.txt`.
   - Tạo module kết nối `app/core/firebase.py`.
   - Tạo Firestore Repository Layer thay thế SQLAlchemy ORM.
   - Xóa service `db` và `pgadmin` khỏi `docker-compose.yml`.
5. **Phase 5: Verification & Testing**:
   - Cập nhật unit tests cho `PdfParserClient`, `MarkdownSectionParser`, và Firestore database.
   - Chạy toàn bộ pytest suite và ruff linting.
