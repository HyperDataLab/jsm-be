# Phase 03: Backend PDF Adapter & Grobid Decommission

**Phase ID:** `phase-03-backend-pdf-adapter`  
**Story Mapping:** Covers US-03 (P1)  
**Status:** Completed  

---

## 1. Mục tiêu
Tích hợp backend chính với `pdf-parser` microservice thông qua `PdfParserClient`, xây dựng adapter `MarkdownSectionParser` để chuyển đổi Markdown thành cấu trúc `sections` học thuật, sau đó loại bỏ hoàn toàn `GrobidClient` và cấu hình GROBID.

---

## 2. Nhiệm vụ cụ thể
1. **Cấu hình môi trường (`.env`, `.env.example`, `app/core/config.py`)**:
   - Thêm `PDF_PARSER_URL=http://localhost:8075` (local) / `http://pdf-parser:8000` (Docker).
   - Thêm `PDF_PARSER_TIMEOUT=60.0`.
   - Xóa bỏ `GROBID_URL`, `GROBID_PORT`, `GROBID_JAVA_OPTS`, `GROBID_TIMEOUT`, `DOCKER_GROBID_URL`.
2. **`app/pipeline/pdf_parser_client.py`**:
   - Class `PdfParserClient`:
     - Phương thức `parse_pdf_sync(pdf_bytes: bytes, filename: str = "paper.pdf") -> dict`.
     - Phương thức `is_alive() -> bool`.
     - Timeout an toàn, xử lý ngoại lệ HTTP, không làm crash process.
3. **`app/pipeline/markdown_adapter.py`**:
   - Class `MarkdownSectionParser`:
     - Tách văn bản Markdown theo heading regex (`r"^(#{1,3})\s+(.+)$"`).
     - Phân tích và trích xuất danh sách section `[{"title": "...", "paragraphs": [...]}]`.
     - Tự động phát hiện và tách riêng phần `References` / `Bibliography`.
4. **Refactor `app/pipeline/stages/fetcher.py` & `app/pipeline/stages/parser.py`**:
   - Thay thế `grobid_client` bằng `pdf_parser_client`.
   - Nếu bài báo tải về dạng PDF, gọi `pdf_parser_client.parse_pdf_sync` để lấy Markdown và lưu trữ.
   - `ParserStage` sử dụng `MarkdownSectionParser` để tạo `sections` sạch cho `NormalizedArticle`.
5. **Gỡ bỏ GROBID**:
   - Xóa tệp `app/pipeline/grobid_client.py`.
   - Xóa container `grobid:` khỏi `docker-compose.yml`.
   - Cập nhật `app/main.py`: thay thế `grobid_alive` bằng `pdf_parser_alive`.

---

## 3. Tệp ảnh hưởng
- `app/core/config.py`
- `.env`
- `.env.example`
- `docker-compose.yml`
- `app/pipeline/pdf_parser_client.py` (Mới)
- `app/pipeline/markdown_adapter.py` (Mới)
- `app/pipeline/stages/fetcher.py`
- `app/pipeline/stages/parser.py`
- `app/main.py`
- `app/pipeline/grobid_client.py` (Xóa)

---

## 4. Tiêu chí nghiệm thu (Acceptance Criteria)
- `grep -rn "GROBID" app/ .env.example docker-compose.yml` không còn kết quả nào.
- Pipeline xử lý file PDF thông qua `pdf_parser_client` và `MarkdownSectionParser` tạo ra các sections hợp lệ (Introduction, Methods, Results, v.v.).
- Toàn bộ unit tests cho pipeline pass 100%.
