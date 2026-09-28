# Phase 04: Firebase Firestore Database Migration

**Phase ID:** `phase-04-firebase-firestore-migration`  
**Story Mapping:** Covers US-04 (P2)  
**Status:** Not Started  

---

## 1. Mục tiêu
Chuyển đổi toàn bộ tầng lưu trữ cơ sở dữ liệu từ PostgreSQL (SQLAlchemy ORM) sang Google Cloud Firebase Firestore NoSQL Database thông qua `firebase-admin` SDK, đồng thời loại bỏ các container `db` (Postgres) và `pgadmin` khỏi hệ thống.

---

## 2. Nhiệm vụ cụ thể
1. **Dependencies & Cấu hình môi trường**:
   - Thêm `firebase-admin>=6.5.0` vào `requirements.txt`.
   - Cấu hình biến môi trường:
     - `FIREBASE_PROJECT_ID=...`
     - `FIREBASE_CREDENTIALS_PATH=...` (đường dẫn file JSON Service Account hoặc cấu hình inline).
   - Xóa bỏ các biến `POSTGRES_*`, `PGADMIN_*`, `DATABASE_URL` trong `.env` và `app/core/config.py`.
2. **Khởi tạo kết nối Firebase (`app/core/firebase.py`)**:
   - Khởi tạo `firebase_admin.initialize_app()`.
   - Cung cấp Firestore client instance: `firestore_db = firestore.client()`.
   - Fallback mock / in-memory dictionary cho môi trường local unit test khi chưa gắn credentials thật.
3. **Repository / DAO Layer (`app/db/repositories/`)**:
   - Xây dựng các repository quản lý Firestore collection:
     - `UserRepository`: CRUD người dùng trong collection `users`.
     - `JournalRepository`: CRUD tạp chí trong collection `journals`.
     - `JournalConfigRepository`: CRUD cấu hình trong collection `journal_configurations`.
     - `JobRepository`: CRUD và cập nhật trạng thái tiến độ pipeline trong collection `analysis_jobs`.
     - `JobArticleRepository`: Lưu trữ, cập nhật trạng thái, lưu parsed/normalized data trong collection `job_articles`.
     - `EvaluationRepository`: Lưu trữ lịch sử đánh giá trong collection `manuscript_evaluations`.
4. **Refactor Routers & Pipeline Services**:
   - Cập nhật các router (`journals`, `users`, `student`, `pipeline runner`) để tiêm repository Firestore thay vì SQLAlchemy `db: Session`.
5. **Dọn sạch Docker Compose**:
   - Xóa service `db:` (PostgreSQL 15) và volume `postgres_data`.
   - Xóa service `pgadmin:` khỏi `docker-compose.yml`.

---

## 3. Tệp ảnh hưởng
- `requirements.txt`
- `docker-compose.yml`
- `.env`
- `.env.example`
- `app/core/config.py`
- `app/core/firebase.py` (Mới)
- `app/db/repositories/` (Mới)
- `app/modules/journals/`
- `app/modules/users/`
- `app/modules/student/`
- `app/pipeline/runner.py`

---

## 4. Tiêu chí nghiệm thu (Acceptance Criteria)
- Đọc / ghi dữ liệu thành công với Firebase Firestore.
- Docker Compose không còn container `jsm_db` và `jsm_pgadmin`.
- Dữ liệu có thể được xem và quản lý trực tiếp trên Firebase Console.
