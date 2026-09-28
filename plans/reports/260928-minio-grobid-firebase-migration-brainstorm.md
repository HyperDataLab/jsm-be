# Brainstorm: MinIO Decommission, GROBID to PyMuPDF4LLM & PostgreSQL to Firebase Migration

**Date:** 2026-09-28  
**Project:** System Journal Miner (JSM) Backend (`jsm-be`)  
**Status:** Brainstorming & Architecture Design  

---

## 1. Executive Summary & User Objectives

The user has specified three significant architectural upgrades for `jsm-be`:
1. **Hoàn tất dọn sạch MinIO**: Đã chuyển sang Cloudinary, cần xóa bỏ toàn bộ tệp, cấu hình, container và volume liên quan đến MinIO.
2. **Thay thế GROBID bằng PyMuPDF4LLM + FastAPI Service**:
   - Loại bỏ GROBID Java container cồng kềnh (yêu cầu 2GB-4GB RAM).
   - Xây dựng một microservice độc lập `services/pdf-parser/` chạy FastAPI + PyMuPDF4LLM bên trong Docker Compose (`pdf-parser:8000`).
   - Giao tiếp qua HTTP nội bộ (`PDF_PARSER_URL=http://pdf-parser:8000`) qua tầng client trừu tượng (`PdfParserClient`).
   - Xử lý adapter chuẩn hóa Markdown/Text sang cấu trúc bài báo phân tầng (`ParsedPaper` / `sections`) để tương thích 100% với các pipeline stage hiện tại.
3. **Chuyển đổi Database từ PostgreSQL + pgAdmin sang Firebase Firestore**:
   - Thay thế PostgreSQL 15 và pgAdmin container bằng Firebase Firestore NoSQL Document Database.
   - Quản trị dữ liệu trực quan qua **Firebase Console** (thay thế hoàn toàn cho pgAdmin).
   - Tái cấu trúc các entities quan hệ sang Collections/Documents (`users`, `journals`, `journal_configurations`, `analysis_jobs`, `job_articles`, `manuscript_evaluations`).

---

## 2. Ideas & Architectural Approaches Explored

### Pillar 1: MinIO Decommission
- **Phương án A (Khuyến nghị)**: Xóa sạch toàn bộ container `minio`, volume `minio_data` trong `docker-compose.yml`, dọn các biến `MINIO_*` cũ trong `.env` / `.env.example`, và thay thế `settings.MINIO_PREFIX` bằng `settings.STORAGE_PREFIX = "raw"` chuẩn hóa.
- **Phương án B**: Giữ lại các biến môi trường MinIO làm fallback dự phòng.  
  *Quyết định:* Loại bỏ theo yêu cầu rõ ràng của người dùng: "xong ròi đã thay thế thì xóa toàn bộ minio nhé".

### Pillar 2: GROBID $\rightarrow$ PyMuPDF4LLM Microservice
- **Phương án A (Khuyến nghị - Microservice độc lập `services/pdf-parser/`)**:
  - Tạo service riêng biệt bằng FastAPI + Uvicorn + `pymupdf4llm` trong thư mục `services/pdf-parser/`.
  - Phơi bày 2 endpoint: `GET /health` và `POST /parse` (nhận `multipart/form-data`).
  - Backend chính chỉ gọi qua HTTP Client trừu tượng `PdfParserClient(settings.PDF_PARSER_URL)`.
  - Ưu điểm: Cách ly hoàn toàn dependencies xử lý PDF nặng (C-libraries của MuPDF, onnxruntime, OCR) khỏi backend core; dễ scale độc lập; build container gọn nhẹ.
- **Phương án B (Nhúng trực tiếp vào main backend)**:
  - Cài trực tiếp `pymupdf4llm` vào `requirements.txt` của backend chính.  
  *Nhược điểm:* Vi phạm yêu cầu kiến trúc của người dùng ("Backend chính → gọi HTTP internal service → PDF Parser Service").

### Pillar 3: PostgreSQL + pgAdmin $\rightarrow$ Firebase Firestore
- **Phương án A (Firebase Admin SDK + Firestore NoSQL Collections)**:
  - Sử dụng `firebase-admin` trong Python.
  - Chuyển 6 bảng quan hệ sang các Collection cấp cao hoặc Subcollection:
    - `/users/{userId}`
    - `/journals/{journalId}`
    - `/journals/{journalId}/configurations/{configId}` (hoặc collection riêng `/journal_configurations/{id}`)
    - `/analysis_jobs/{jobId}`
    - `/analysis_jobs/{jobId}/articles/{articleId}` (hoặc collection riêng `/job_articles/{id}`)
    - `/manuscript_evaluations/{evalId}`
  - pgAdmin 4 được loại bỏ hoàn toàn khỏi `docker-compose.yml` vì Firebase Console đã cung cấp giao diện trực quan hóa, tìm kiếm và truy vấn dữ liệu trực tuyến.
- **Phương án B (Firebase Realtime Database)**:
  - Dữ liệu có tính chất tài liệu lớn (`parsed_data`, `result_snapshot` dạng JSON sâu), Firestore phù hợp hơn hẳn Realtime DB do hỗ trợ truy vấn đa trường và dung lượng document 1MB.

---

## 3. GROBID vs PyMuPDF4LLM Capability & Semantic Mapping

| Khả năng của GROBID | Giải pháp thay thế qua PyMuPDF4LLM | Trạng thái | Ghi chú kỹ thuật |
| :--- | :--- | :--- | :--- |
| **Fulltext extraction** | `pymupdf4llm.to_markdown(doc)` | **Supported** | Trích xuất toàn bộ text dưới dạng Markdown chuẩn, giữ định dạng đậm, nghiêng, danh sách. |
| **Page-based text & chunks** | `pymupdf4llm.to_markdown(doc, page_chunks=True)` | **Supported** | Trả về danh sách từng trang kèm `page_number`, `metadata`, `tables`. |
| **Table extraction** | PyMuPDF-Layout tích hợp sẵn trong PyMuPDF4LLM | **Supported** | Chuyển đổi bảng biểu thành Markdown tables chuẩn hoặc HTML tables. |
| **Metadata cơ bản (Title, Author)** | `metadata` từ PDF trailer/catalog | **Supported** (Fallback) | Lấy từ `chunk['metadata']`. Nếu PDF thiếu metadata, derive từ Header 1 đầu tiên của Markdown. |
| **Section Hierarchy (Intro, Methods, ...)** | Markdown Heading Parser Adapter (`#`, `##`, `###`) | **Supported** (via Adapter) | Tách các đoạn theo tiêu đề mục Markdown thành `{"title": "...", "paragraphs": [...]}`. |
| **TEI-XML schema** | Thay bằng Clean JSON / Markdown | **Supported** | Bỏ phụ thuộc vào XML/LXML/BeautifulSoup, lưu trực tiếp cấu trúc JSON sạch. |
| **Tách References / Bibliography** | Heuristic Heading Detection (`## References`) | **Supported** (via Adapter) | Nhận diện section tài liệu tham khảo và tách riêng khỏi nội dung chính. |
| **Chi tiết Citation / Authors Affiliation** | Không có CRF Model chuyên biệt | **Partial / Optional** | PyMuPDF4LLM không gán nhãn BIO từng token tác giả/affiliation như GROBID CRF; đặt trường này optional/null nếu không có metadata. |

---

## 4. Rủi ro & Điểm cần lưu ý (Risks & Mitigations)

1. **Hiệu năng & Định dạng bảng biểu**: PyMuPDF4LLM nhanh hơn GROBID từ 5–10 lần, tiêu tốn ít RAM hơn rất nhiều (~100MB vs 2GB của Grobid JVM).
2. **Khác biệt cấu trúc Section**: GROBID tự động gán nhãn XML `<div type="intro">`. Với PyMuPDF4LLM, ta sử dụng adapter phân tích cú pháp tiêu đề Markdown (Regex header splitting) để sinh ra `sections` tương đương.
3. **Mô hình truy vấn NoSQL Firestore**:
   - Truy vấn lọc kép (ví dụ: `job_id == ...` và `status == ...`) trong Firestore yêu cầu composite index hoặc truy vấn theo collection/subcollection.
   - Các tác vụ batch (cập nhật trạng thái nhiều bài báo) cần sử dụng `db.batch()` của Firebase.
   - Cần cung cấp tệp Service Account Credentials (`firebase-credentials.json`) trong môi trường dev & prod.

---

## 5. Kế hoạch triển khai chia theo giai đoạn

- **Giai đoạn 1**: Xóa sạch MinIO (Code, Config, Docker Compose, Env).
- **Giai đoạn 2**: Xây dựng PyMuPDF4LLM FastAPI Service (`services/pdf-parser`) và Dockerfile.
- **Giai đoạn 3**: Refactor Backend Adapter (`PdfParserClient`, `ParserStage`, `FetcherStage`).
- **Giai đoạn 4**: Chuyển đổi Database & Model từ PostgreSQL/SQLAlchemy sang Firebase Admin SDK/Firestore và gỡ bỏ pgAdmin container.
- **Giai đoạn 5**: Viết unit/integration tests và cập nhật tài liệu kiểm thử.
