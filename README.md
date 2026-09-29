# System Journal Miner (`jsm-be`) - Hyperdatalab

Backend REST API cho hệ thống **System Journal Miner (SJM)** được phát triển bởi **Hyperdatalab**, xây dựng theo kiến trúc **Modular + Layered Architecture** bằng **FastAPI**, **SQLAlchemy ORM**, **Pydantic v2**, **PostgreSQL**, và **Alembic**.

---

## 🏛 Kiến trúc hệ thống

Dự án tuân thủ nghiêm ngặt quy tắc phân tầng (Layered) trong từng Module:

```
HTTP Request
     ↓
Router / Controller   ──> Nhận HTTP request, validate schema, gọi service, trả response
     ↓
Service               ──> Xử lý toàn bộ business logic, workflow, permission check
     ↓
Repository            ──> Truy vấn database (CRUD, filter, pagination) bằng SQLAlchemy
     ↓
SQLAlchemy ORM        ──> ORM Models (Mapped columns, UUID primary keys)
     ↓
PostgreSQL Database
```

---

## 📁 Cấu trúc thư mục

```text
jsm-be/
├── app/
│   ├── main.py                  # Entrypoint FastAPI app, middlewares, docs
│   ├── core/                    # Cấu hình dùng chung toàn hệ thống
│   │   ├── config.py            # Pydantic Settings load từ .env
│   │   ├── database.py          # SQLAlchemy Engine, SessionLocal, Base, get_db
│   │   ├── security.py          # Bcrypt hashing, JWT access & refresh tokens
│   │   ├── exceptions.py        # Custom exceptions & exception handlers
│   │   └── dependencies.py      # Global route dependencies
│   ├── common/                  # Reusable patterns
│   │   ├── schemas/             # Base Pydantic models (from_attributes=True)
│   │   ├── responses/           # SuccessResponse, PaginatedResponse
│   │   ├── pagination/          # PaginationParams
│   │   ├── exceptions/          # HTTP exception re-exports
│   │   └── utils/               # Datetime helpers
│   ├── modules/                 # Business modules độc lập
│   │   ├── auth/                # Login, Refresh token, Current User dependencies
│   │   ├── users/               # CRUD Users, User Roles
│   │   ├── journals/            # Academic Journals Registry
│   │   └── publications/        # Paper Submission & Review Workflow
│   └── api/
│       └── router.py            # Aggregated API v1 Router (/api/v1)
├── migrations/                  # Alembic database migrations
│   ├── env.py
│   └── versions/
├── tests/                       # Automated tests (Pytest + In-memory SQLite)
│   ├── conftest.py
│   ├── unit/
│   └── integration/
├── .env.example
├── alembic.ini
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
└── README.md
```

---

## 🚀 Hướng dẫn cài đặt & Khởi chạy

### 1. Yêu cầu môi trường
* Python 3.11+
* PostgreSQL 15+ (hoặc Docker)

### 2. Cài đặt Dependencies

```bash
# Tạo virtual environment
python -m venv .venv

# Kích hoạt trên Windows:
.venv\Scripts\activate
# Hoặc trên Linux/macOS:
source .venv/bin/activate

# Cài đặt thư viện
pip install -r requirements.txt
```

### 3. Cấu hình biến môi trường
Sao chép file `.env.example` thành `.env` và điều chỉnh các tham số cần thiết:

```bash
cp .env.example .env
```

### 4. Initialize PostgreSQL

```bash
# Start PostgreSQL and initialize the schema
docker compose up -d postgres db-init

```

On a production server, set `POSTGRES_PASSWORD` in the server `.env` before the
first deploy. The CD workflow initializes PostgreSQL before starting the API.
All application data is stored in PostgreSQL.

### 5. Chạy ứng dụng Development Server

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

For a host-run development server, run `python -m app.db.init` first and set
`DATABASE_URL` to the host-mapped PostgreSQL port.

Truy cập:
* **API Swagger UI**: [http://localhost:8000/docs](http://localhost:8000/docs)
* **ReDoc Documentation**: [http://localhost:8000/redoc](http://localhost:8000/redoc)
* **Health Check**: [http://localhost:8000/health](http://localhost:8000/health)

---

## 🐳 Khởi chạy bằng Docker Compose

Chạy PostgreSQL, Redis, FastAPI và worker:

```bash
docker-compose up --build -d
```

* **FastAPI Backend**: `http://localhost:8000/docs`
* **PostgreSQL**: `localhost:5433` (cấu hình qua `POSTGRES_PORT`)

---

## Automated Tests

Run the repository test suite with:

```bash
pytest tests/ -v
```
