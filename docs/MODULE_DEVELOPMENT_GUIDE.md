# Hướng dẫn Phát triển Module Chuẩn trong Dự án (`jsm-be`)

> **Dành cho:** Developer và AI Assistant tham gia phát triển dự án.  
> **Mục tiêu:** Đảm bảo tất cả các module được xây dựng đồng nhất, tuân thủ nghiêm ngặt mô hình **Modular + Layered Architecture**, dễ bảo trì, dễ mở rộng và dễ test.

---

## 1. Tổng quan Kiến trúc (Modular + Layered Architecture)

Mỗi module nghiệp vụ (business module) trong thư mục `app/modules/<module_name>/` là một đơn vị độc lập. Không được viết code nghiệp vụ dồn cục vào một file lớn hay đặt lẫn lộn giữa các tầng.

### Luồng xử lý dữ liệu chuẩn (Data Flow)

```text
HTTP Request
     ↓
[1. Router / Controller]   ──> Nhận request, validate schema, gọi Service, trả HTTP Response
     ↓
[2. Service]               ──> Chứa toản bộ Business Logic, Transaction flow, Permission check
     ↓
[3. Repository]            ──> Thực hiện DB queries (CRUD, Filter, Pagination) bằng SQLAlchemy
     ↓
[4. SQLAlchemy ORM]        ──> ORM Models (Table schema, UUID PK, Relationships)
     ↓
[PostgreSQL Database]
```

### Quy tắc bất di bất dịch (Golden Rules)
1. **Router KHÔNG chứa business logic** và KHÔNG truy vấn database trực tiếp.
2. **Service KHÔNG thực thi raw queries/SQLAlchemy queries** trực tiếp nếu có thể đưa vào Repository.
3. **Repository KHÔNG chứa business rules** (như validate quyền hạn, gửi email, hash mật khẩu).
4. **KHÔNG bao giờ trả ORM model trực tiếp ra API client**. Luôn chuyển đổi qua Pydantic Response Schema (`SuccessResponse[T]`, `PaginatedResponse[T]`).
5. **Khóa chính (Primary Key)** của tất cả bảng ưu tiên dùng `UUID` (version 4) để tránh rò rỉ id tuần tự.

---

## 2. Cấu trúc thư mục của một Module chuẩn

Khi phát triển một module mới (ví dụ: `journals`), cấu trúc folder bắt buộc phải có dạng:

```text
app/modules/journals/
├── __init__.py           # Export các thành phần chính nếu cần
├── models.py             # SQLAlchemy ORM Models
├── schemas.py            # Pydantic Schemas (Request body, Query, Response)
├── repository.py         # Data Access Layer (CRUD, Queries)
├── service.py            # Business Logic Layer
├── router.py             # FastAPI APIRouter (Endpoints, HTTP status codes)
└── dependencies.py       # (Tùy chọn) Dependencies riêng của module (nếu có)
```

---

## 3. Trách nhiệm chi tiết & Code mẫu từng file

### 3.1. `models.py` (SQLAlchemy ORM Model)
- Kế thừa từ `app.core.database.Base`.
- Sử dụng UUID v4 làm primary key.
- Có sẵn `created_at` và `updated_at` sử dụng UTC timezone-aware.

```python
import uuid
from datetime import datetime
from sqlalchemy import Boolean, DateTime, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.common.utils.datetime_utils import utc_now
from app.core.database import Base


class Journal(Base):
    __tablename__ = "journals"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    issn: Mapped[str] = mapped_column(String(20), unique=True, index=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )
```

---

### 3.2. `schemas.py` (Pydantic Schemas)
- Kế thừa `BaseSchema` cho Request models và `BaseResponse` cho Response models từ `app.common.schemas.base`.
- Luôn chia tách rõ: `Create`, `Update`, và `Response`.

```python
import uuid
from datetime import datetime
from pydantic import Field

from app.common.schemas.base import BaseResponse, BaseSchema


# ── Request Schemas ──────────────────────────────────────────────
class JournalCreate(BaseSchema):
    name: str = Field(..., min_length=2, max_length=255, description="Tên tạp chí")
    issn: str = Field(..., min_length=8, max_length=20, description="Mã ISSN")
    description: str | None = None


class JournalUpdate(BaseSchema):
    name: str | None = Field(None, min_length=2, max_length=255)
    issn: str | None = Field(None, min_length=8, max_length=20)
    description: str | None = None
    is_active: bool | None = None


# ── Response Schema ──────────────────────────────────────────────
class JournalResponse(BaseResponse):
    id: uuid.UUID
    name: str
    issn: str
    description: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime
```

---

### 3.3. `repository.py` (Database Access)
- Nhận `db: Session` qua constructor `__init__`.
- Chứa các hàm `get_by_id`, `list`, `count`, `create`, `update`, `delete`.
- Không chứa nghiệp vụ điều kiện (như kiểm tra mật khẩu hay check quyền).

```python
import uuid
from typing import Sequence
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.journals.models import Journal
from app.modules.journals.schemas import JournalCreate, JournalUpdate


class JournalRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, journal_id: uuid.UUID) -> Journal | None:
        return self.db.execute(
            select(Journal).where(Journal.id == journal_id)
        ).scalar_one_or_none()

    def get_by_name(self, name: str) -> Journal | None:
        return self.db.execute(
            select(Journal).where(Journal.name == name)
        ).scalar_one_or_none()

    def get_by_issn(self, issn: str) -> Journal | None:
        return self.db.execute(
            select(Journal).where(Journal.issn == issn)
        ).scalar_one_or_none()

    def list_journals(self, offset: int = 0, limit: int = 20) -> Sequence[Journal]:
        return (
            self.db.execute(
                select(Journal)
                .offset(offset)
                .limit(limit)
                .order_by(Journal.created_at.desc())
            )
            .scalars()
            .all()
        )

    def count_journals(self) -> int:
        return self.db.execute(select(func.count(Journal.id))).scalar() or 0

    def create(self, journal_in: JournalCreate) -> Journal:
        journal = Journal(
            name=journal_in.name,
            issn=journal_in.issn,
            description=journal_in.description,
        )
        self.db.add(journal)
        self.db.commit()
        self.db.refresh(journal)
        return journal

    def update(self, journal: Journal, journal_in: JournalUpdate) -> Journal:
        update_data = journal_in.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(journal, field, value)
        self.db.commit()
        self.db.refresh(journal)
        return journal

    def delete(self, journal: Journal) -> None:
        self.db.delete(journal)
        self.db.commit()
```

---

### 3.4. `service.py` (Business Logic)
- Nhận `db: Session` và khởi tạo Repository tương ứng.
- Xử lý validate tính duy nhất, logic phân trang (`PaginatedResponse`), throw HTTP exceptions chuẩn (`NotFoundException`, `ConflictException`, v.v.).

```python
import math
import uuid
from sqlalchemy.orm import Session

from app.common.exceptions.http_exceptions import ConflictException, NotFoundException
from app.common.pagination.params import PaginationParams
from app.common.responses.response import PaginatedResponse, PaginationMeta
from app.modules.journals.models import Journal
from app.modules.journals.repository import JournalRepository
from app.modules.journals.schemas import JournalCreate, JournalResponse, JournalUpdate


class JournalService:
    def __init__(self, db: Session):
        self.repo = JournalRepository(db)

    def get_journal_by_id(self, journal_id: uuid.UUID) -> Journal:
        journal = self.repo.get_by_id(journal_id)
        if not journal:
            raise NotFoundException(detail=f"Journal với ID {journal_id} không tồn tại")
        return journal

    def list_journals(self, pagination: PaginationParams) -> PaginatedResponse[JournalResponse]:
        items = self.repo.list_journals(offset=pagination.offset, limit=pagination.size)
        total = self.repo.count_journals()
        total_pages = math.ceil(total / pagination.size) if total > 0 else 1

        responses = [JournalResponse.model_validate(j) for j in items]

        return PaginatedResponse(
            data=responses,
            meta=PaginationMeta(
                total_items=total,
                total_pages=total_pages,
                current_page=pagination.page,
                page_size=pagination.size,
                has_next=pagination.page < total_pages,
                has_previous=pagination.page > 1,
            ),
        )

    def create_journal(self, journal_in: JournalCreate) -> Journal:
        if self.repo.get_by_name(journal_in.name):
            raise ConflictException(detail=f"Tên tạp chí '{journal_in.name}' đã tồn tại")
        if self.repo.get_by_issn(journal_in.issn):
            raise ConflictException(detail=f"Mã ISSN '{journal_in.issn}' đã tồn tại")
        return self.repo.create(journal_in)

    def update_journal(self, journal_id: uuid.UUID, journal_in: JournalUpdate) -> Journal:
        journal = self.get_journal_by_id(journal_id)
        if journal_in.name and journal_in.name != journal.name:
            if self.repo.get_by_name(journal_in.name):
                raise ConflictException(detail=f"Tên tạp chí '{journal_in.name}' đã tồn tại")
        if journal_in.issn and journal_in.issn != journal.issn:
            if self.repo.get_by_issn(journal_in.issn):
                raise ConflictException(detail=f"Mã ISSN '{journal_in.issn}' đã tồn tại")
        return self.repo.update(journal, journal_in)

    def delete_journal(self, journal_id: uuid.UUID) -> None:
        journal = self.get_journal_by_id(journal_id)
        self.repo.delete(journal)
```

---

### 3.5. `router.py` (FastAPI Endpoints)
- Khởi tạo router: `router = APIRouter(prefix="/<name>", tags=["<Name>"])`.
- Inject `db: Session = Depends(get_db)`.
- Bọc data trả về bằng `SuccessResponse` hoặc `PaginatedResponse`.

```python
import uuid
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.common.pagination.params import PaginationParams
from app.common.responses.response import PaginatedResponse, SuccessResponse
from app.core.database import get_db
from app.modules.journals.schemas import JournalCreate, JournalResponse, JournalUpdate
from app.modules.journals.service import JournalService

router = APIRouter(prefix="/journals", tags=["Journals"])


@router.get(
    "",
    response_model=PaginatedResponse[JournalResponse],
    summary="Danh sách tạp chí",
    description="Lấy danh sách các tạp chí có phân trang.",
)
def list_journals(
    pagination: PaginationParams = Depends(),
    db: Session = Depends(get_db),
):
    service = JournalService(db)
    return service.list_journals(pagination)


@router.post(
    "",
    response_model=SuccessResponse[JournalResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Tạo mới tạp chí",
)
def create_journal(
    payload: JournalCreate,
    db: Session = Depends(get_db),
):
    service = JournalService(db)
    journal = service.create_journal(payload)
    return SuccessResponse(
        data=JournalResponse.model_validate(journal),
        message="Tạo tạp chí thành công",
    )


@router.get(
    "/{journal_id}",
    response_model=SuccessResponse[JournalResponse],
    summary="Chi tiết tạp chí",
)
def get_journal(
    journal_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    service = JournalService(db)
    journal = service.get_journal_by_id(journal_id)
    return SuccessResponse(data=JournalResponse.model_validate(journal))


@router.patch(
    "/{journal_id}",
    response_model=SuccessResponse[JournalResponse],
    summary="Cập nhật tạp chí",
)
def update_journal(
    journal_id: uuid.UUID,
    payload: JournalUpdate,
    db: Session = Depends(get_db),
):
    service = JournalService(db)
    journal = service.update_journal(journal_id, payload)
    return SuccessResponse(
        data=JournalResponse.model_validate(journal),
        message="Cập nhật tạp chí thành công",
    )


@router.delete(
    "/{journal_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Xóa tạp chí",
)
def delete_journal(
    journal_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    service = JournalService(db)
    service.delete_journal(journal_id)
```

---

## 4. Các bước đăng ký Module vào hệ thống

Sau khi tạo xong các file trong module, thực hiện 2 bước bắt buộc sau:

### Bước 1: Đăng ký Router vào `app/api/router.py`
Mở `app/api/router.py` và thêm:

```python
from app.modules.journals.router import router as journals_router

api_v1_router.include_router(journals_router)
```

### Bước 2: Đăng ký Model vào Alembic (`migrations/env.py`)
Mở `migrations/env.py` để Alembic có thể tự động sinh migration script:

```python
import app.modules.journals.models  # noqa
```

### Bước 3: Tạo và chạy Database Migration

```bash
# 1. Tự động sinh file migration
alembic revision --autogenerate -m "create_journals_table"

# 2. Áp dụng migration lên database
alembic upgrade head
```

---

## 5. Viết Test cho Module

Tất cả các module mới phải đi kèm ít nhất 1 integration test trong thư mục `tests/integration/`:

Ví dụ: `tests/integration/test_journals.py`:

```python
from fastapi.testclient import TestClient


def test_create_and_get_journal(client: TestClient):
    payload = {
        "name": "Journal of AI Research",
        "issn": "1234-5678",
        "description": "Top tier AI journal",
    }
    # 1. Tạo mới
    res = client.post("/api/v1/journals", json=payload)
    assert res.status_code == 201
    journal_id = res.json()["data"]["id"]

    # 2. Lấy chi tiết
    get_res = client.get(f"/api/v1/journals/{journal_id}")
    assert get_res.status_code == 200
    assert get_res.json()["data"]["name"] == "Journal of AI Research"
```

Chạy test bằng lệnh:
```bash
pytest tests/ -v
```

---

## 6. Checklist kiểm tra chuẩn cho Developer & AI

Mỗi khi tạo hoặc review một module, hãy đối chiếu với checklist sau:

- [ ] Folder nằm tại `app/modules/<module_name>/`.
- [ ] Khóa chính của ORM Model dùng UUID v4 (`uuid.UUID`).
- [ ] Schemas kế thừa từ `BaseSchema` hoặc `BaseResponse`.
- [ ] Router không chứa business logic hoặc câu lệnh SQLAlchemy `select()`/`commit()`.
- [ ] Service xử lý mọi lỗi bằng `AppException` (ví dụ `NotFoundException`, `ConflictException`).
- [ ] Repository chỉ làm việc với SQLAlchemy Session, không chứa business rules.
- [ ] Đã đăng ký router vào `app/api/router.py`.
- [ ] Đã import model vào `migrations/env.py`.
- [ ] Đã viết integration test và test pass 100%.
