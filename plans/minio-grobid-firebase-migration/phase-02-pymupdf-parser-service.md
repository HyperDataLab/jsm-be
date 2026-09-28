# Phase 02: PyMuPDF4LLM FastAPI Microservice

**Phase ID:** `phase-02-pymupdf-parser-service`  
**Story Mapping:** Covers US-02 (P1)  
**Status:** Completed  

---

## 1. Mục tiêu
Xây dựng một microservice độc lập `services/pdf-parser/` chạy Python 3.12 + FastAPI + Uvicorn + `pymupdf4llm>=1.28.2`, đóng gói thành Docker container và tích hợp vào `docker-compose.yml`.

---

## 2. Nhiệm vụ cụ thể
1. **Khởi tạo cấu trúc thư mục `services/pdf-parser/`**:
   ```text
   services/pdf-parser/
   ├── app/
   │   ├── __init__.py
   │   ├── main.py
   │   ├── schemas.py
   │   └── parser.py
   ├── requirements.txt
   ├── Dockerfile
   └── .dockerignore
   ```
2. **`services/pdf-parser/requirements.txt`**:
   - `fastapi>=0.115.0`
   - `uvicorn[standard]>=0.30.6`
   - `python-multipart>=0.0.9`
   - `pymupdf4llm>=1.28.2`
   - `pydantic>=2.8.0`
3. **`services/pdf-parser/app/schemas.py`**:
   - `PageChunk`: `page: int`, `text: str`
   - `PdfMetadata`: `title: str | None`, `author: str | None`, `page_count: int`
   - `PdfParseResponse`: `filename: str`, `markdown: str`, `pages: list[PageChunk]`, `metadata: PdfMetadata`
4. **`services/pdf-parser/app/parser.py`**:
   - Hàm `parse_pdf_file(temp_path: str, filename: str) -> PdfParseResponse`.
   - Gọi `pymupdf4llm.to_markdown(temp_path, page_chunks=True)`.
   - Trích xuất `full_markdown`, `pages`, và `metadata` an toàn, bắt ngoại lệ và trả về schema chuẩn hóa.
5. **`services/pdf-parser/app/main.py`**:
   - Endpoint `GET /health` trả về `{"status": "ok"}`.
   - Endpoint `POST /parse` nhận `UploadFile`:
     - Kiểm tra header Content-Type hoặc phần mở rộng `.pdf`.
     - Lưu file temporary vào thư mục tạm hệ điều hành.
     - Sử dụng `try ... finally` để đảm bảo file tạm luôn được xóa sạch (`os.remove(temp_path)`).
     - Trả về `PdfParseResponse`.
6. **`services/pdf-parser/Dockerfile`**:
   - Python 3.12-slim base image.
   - Install dependencies.
   - Non-root user for security.
   - Expose port `8000`.
   - Healthcheck sử dụng `python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"` hoặc curl.
7. **Cập nhật `docker-compose.yml`**:
   - Thêm service `pdf-parser`:
     ```yaml
     pdf-parser:
       build:
         context: ./services/pdf-parser
       container_name: jsm_pdf_parser
       restart: unless-stopped
       expose:
         - "8000"
     ```

---

## 3. Tệp ảnh hưởng
- `services/pdf-parser/app/__init__.py`
- `services/pdf-parser/app/main.py`
- `services/pdf-parser/app/schemas.py`
- `services/pdf-parser/app/parser.py`
- `services/pdf-parser/requirements.txt`
- `services/pdf-parser/Dockerfile`
- `services/pdf-parser/.dockerignore`
- `docker-compose.yml`

---

## 4. Tiêu chí nghiệm thu (Acceptance Criteria)
- Microservice khởi động thành công và phản hồi `GET /health` 200 OK.
- Gửi file PDF mẫu qua `POST /parse` trả về đúng định dạng JSON có `filename`, `markdown`, `pages`, `metadata`.
- File tạm biến mất khỏi đĩa sau mỗi lần gọi API.
