# Plan: MinIO Decommission, GROBID to PyMuPDF4LLM & PostgreSQL to Firebase Migration

**Mode:** Structured Pipeline  
**Risk:** high-risk — Migrates database layer to Firebase Firestore, removes GROBID in favor of PyMuPDF4LLM microservice, and decommissions MinIO infrastructure.  
**Spec:** `plans/minio-grobid-firebase-migration/spec.md`  
**Status:** In Progress  

---

## 1. Executive Summary

Kế hoạch này hướng dẫn chi tiết quy trình chuyển đổi kiến trúc 3 phần cho backend `jsm-be`:
1. **Dọn sạch MinIO hoàn toàn (Phase 1)**: Xóa service container, volume `minio_data` trong `docker-compose.yml`, dọn các biến `MINIO_*` cũ trong `.env`/`config.py`.
2. **PyMuPDF4LLM FastAPI Service (Phase 2)**: Tạo microservice độc lập tại `services/pdf-parser/` chạy FastAPI + PyMuPDF4LLM, đóng gói Dockerfile và bổ sung vào `docker-compose.yml`.
3. **Backend PDF Adapter & Grobid Decommission (Phase 3)**: Xây dựng `PdfParserClient` và `MarkdownSectionParser` adapter ở backend, tích hợp vào `FetcherStage` và `ParserStage`, sau đó loại bỏ hoàn toàn `GrobidClient` và container GROBID.
4. **Firebase Firestore Database Migration (Phase 4)**: Chuyển đổi 6 thực thể dữ liệu từ SQLAlchemy/PostgreSQL sang Firebase Admin SDK/Firestore, xóa container `jsm_db` và `jsm_pgadmin`.
5. **Testing, Verification & Cleanup (Phase 5)**: Chạy test suite, kiểm tra linting bằng ruff, xác nhận không còn runtime dependency cũ.

---

## 2. Phase Breakdown

| Phase ID | Tên Phase | Ưu tiên | Trọng tâm chính |
| :--- | :--- | :--- | :--- |
| `phase-01-minio-decommission` | Dọn sạch MinIO | P1 | Xóa container, volume, biến config `MINIO_*` |
| `phase-02-pymupdf-parser-service` | PyMuPDF4LLM FastAPI Service | P1 | Tạo microservice `services/pdf-parser/` + Dockerfile |
| `phase-03-backend-pdf-adapter` | Backend PDF Client & Adapter | P1 | `PdfParserClient`, `MarkdownSectionParser`, gỡ GROBID |
| `phase-04-firebase-firestore-migration` | Firebase Firestore Migration | P2 | Thay PostgreSQL + pgAdmin bằng Firebase Firestore |
| `phase-05-testing-and-verification` | Testing & System Verification | P1 | Unit tests, End-to-End pipeline verification |

---

## 3. Risks & Mitigations

- **Rủi ro 1: Định dạng Heading Markdown không đồng nhất giữa các nhà xuất bản**:
  - *Giảm thiểu:* `MarkdownSectionParser` hỗ trợ cả Header ATX (`#`, `##`, `###`), Header gạch chân (`===`, `---`), và nhận diện các section học thuật phổ biến (Abstract, Introduction, Methods, Results, Discussion, Conclusion, References).
- **Rủi ro 2: Khác biệt mô hình quan hệ SQL vs Document NoSQL Firestore**:
  - *Giảm thiểu:* Thiết kế collection cấp cao với Document ID chuẩn (`UUID`), cung cấp repository abstraction tương đương SQLAlchemy session methods (`get`, `save`, `query_by_status`, `delete`).
- **Rủi ro 3: Downtime khi chuyển đổi**:
  - *Giảm thiểu:* Triển khai độc lập từng phase, đảm bảo phase trước test pass 100% trước khi bắt đầu phase tiếp theo.
