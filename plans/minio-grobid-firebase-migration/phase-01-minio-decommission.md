# Phase 01: MinIO Decommission

**Phase ID:** `phase-01-minio-decommission`  
**Story Mapping:** Covers US-01 (P1)  
**Status:** Completed  

---

## 1. Mục tiêu
Loại bỏ hoàn toàn dịch vụ, cấu hình và tệp dư thừa liên quan đến MinIO khỏi codebase, cấu hình môi trường và Docker Compose.

---

## 2. Nhiệm vụ cụ thể
1. **`docker-compose.yml`**:
   - Xóa bỏ service block `minio:`.
   - Xóa volume `minio_data` khỏi khối `volumes:`.
   - Xóa các biến môi trường `MINIO_*` khỏi service `api` và `worker`.
2. **Cấu hình môi trường (`.env` & `.env.example`)**:
   - Xóa bỏ khối `(Deprecated) Cấu hình MinIO cũ` (`MINIO_ENDPOINT`, `MINIO_ACCESS_KEY`, `MINIO_SECRET_KEY`, `MINIO_BUCKET_NAME`, `MINIO_PREFIX`, `MINIO_SECURE`, `MINIO_PORT`, `MINIO_CONSOLE_PORT`, `MINIO_BROWSER`).
   - Đảm bảo chỉ còn cấu hình Cloudinary rõ ràng.
3. **`app/core/config.py`**:
   - Xóa các trường `MINIO_*` khỏi class `Settings`.
   - Thêm trường `STORAGE_PREFIX: str = "raw"` thay thế cho `MINIO_PREFIX`.
4. **`app/pipeline/storage.py` & `app/pipeline/runner.py`**:
   - Thay thế các lời gọi `settings.MINIO_PREFIX` bằng `settings.STORAGE_PREFIX`.
   - Dọn dẹp các ghi chú cũ liên quan đến MinIO.
5. **`requirements.txt`**:
   - Bỏ thư viện `minio>=7.2.7` nếu không còn bất kỳ module nào tham chiếu.

---

## 3. Tệp ảnh hưởng
- `docker-compose.yml`
- `.env`
- `.env.example`
- `app/core/config.py`
- `app/pipeline/storage.py`
- `app/pipeline/runner.py`
- `requirements.txt`

---

## 4. Tiêu chí nghiệm thu (Acceptance Criteria)
- Chạy `grep -rn "MINIO" app/ .env.example docker-compose.yml` trả về 0 kết quả.
- `uvx ruff check app/ tests/` và `uvx ruff format --check app/ tests/` không có lỗi.
- `pytest tests/` pass 100%.
