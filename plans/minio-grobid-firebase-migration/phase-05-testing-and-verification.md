# Phase 05: Testing, System Verification & Documentation

**Phase ID:** `phase-05-testing-and-verification`  
**Story Mapping:** Verification Gate for US-01, US-02, US-03, US-04  
**Status:** Not Started  

---

## 1. Mục tiêu
Thực hiện toàn bộ quá trình kiểm thử tự động, tích hợp end-to-end, rà soát mã nguồn chết (dead code) và cập nhật tài liệu vận hành cho toàn hệ thống sau khi chuyển đổi xong 3 trụ cột (MinIO $\rightarrow$ Cloudinary, GROBID $\rightarrow$ PyMuPDF4LLM, Postgres $\rightarrow$ Firebase).

---

## 2. Nhiệm vụ cụ thể
1. **Unit & Integration Tests**:
   - Viết test cho `services/pdf-parser`: `/health`, `/parse` thành công, xử lý file non-pdf, xử lý file pdf hỏng.
   - Viết test cho `PdfParserClient` và `MarkdownSectionParser` adapter trong `tests/unit/test_pdf_parser.py`.
   - Cập nhật các test fixtures trong `tests/` để tương thích với Firestore Repository.
2. **Code Cleanup & Anti-Slop**:
   - Rà soát toàn bộ project đảm bảo không còn import hoặc references đến `minio`, `grobid`, `lxml` không cần thiết.
   - Chạy `uvx ruff check app/ tests/` và `uvx ruff format --check app/ tests/`.
3. **Cập nhật tài liệu**:
   - Cập nhật `README.md` với kiến trúc mới.
   - Hướng dẫn chạy local:
     ```bash
     docker compose up -d pdf-parser
     uv run uvicorn app.main:app --reload
     ```
   - Hướng dẫn kiểm tra qua curl:
     ```bash
     curl -X POST -F "file=@sample.pdf" http://localhost:8000/parse
     ```

---

## 3. Tiêu chí nghiệm thu (Acceptance Criteria)
- Toàn bộ test suite `pytest tests/` pass 100%.
- Không còn bất kỳ runtime dependency nào của MinIO hay GROBID.
- Docker Compose build sạch sẽ, các service `pdf-parser`, `api`, `worker` khởi động trơn tru.
