# Phase 01: Environment & GROBID Setup

## Canonical Phase ID: `phase-01-environment-and-grobid-setup`
**Status:** completed  
**Priority:** P1  
**Covers stories:** US-02, US-04

## Mục tiêu
Đảm bảo container GROBID (`jsm_grobid`) đã chạy và phản hồi tốt trong mạng Docker nội bộ, đồng thời xác nhận cờ `AUTO_CLEANUP_RAW_FILES = false` đã có hiệu lực trên toàn bộ worker để các tệp tải về được lưu giữ vĩnh viễn trên MinIO.

## Nhiệm vụ cụ thể (Tasks)
1. Kiểm tra trạng thái container GROBID và endpoint `/api/isalive` từ trong container `jsm_worker`.
2. Kiểm tra biến môi trường `AUTO_CLEANUP_RAW_FILES` trong `app/core/config.py` và `docker-compose.yml`, đảm bảo giá trị là `False`.
3. Kiểm tra kết nối tới MinIO bucket `jsm-articles` và cấp quyền ghi.

## Files affected
- `app/core/config.py`
- `docker-compose.yml`

## Dependencies
- Không có (Phase khởi tạo).

## Tests & Acceptance Criteria
- Lệnh `httpx.get("http://grobid:8070/api/isalive")` từ `jsm_worker` trả về HTTP 200 `true`.
- Cấu hình `settings.AUTO_CLEANUP_RAW_FILES == False`.
- Bucket `jsm-articles` sẵn sàng trên MinIO.

## Risks & Notes
- Nếu worker chưa nhận cấu hình mới, khởi động lại container worker bằng `docker restart jsm_worker`.
