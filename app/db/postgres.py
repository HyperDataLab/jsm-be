"""PostgreSQL persistence adapter for application records."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from enum import Enum
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, String, create_engine, func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from app.core.config import settings


class Base(DeclarativeBase):
    pass


class RecordMixin:
    id: Mapped[str] = mapped_column(String(255), primary_key=True)
    data: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=dict
    )
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)


class UserRecord(RecordMixin, Base):
    __tablename__ = "users"
    email: Mapped[str | None] = mapped_column(String(320), unique=True, index=True)
    full_name: Mapped[str | None] = mapped_column(String(500))
    role: Mapped[str | None] = mapped_column(String(40), index=True)
    is_active: Mapped[bool | None] = mapped_column(Boolean)


class JournalRecord(RecordMixin, Base):
    __tablename__ = "journals"
    title: Mapped[str | None] = mapped_column(String(1000), index=True)
    openalex_id: Mapped[str | None] = mapped_column(String(255), unique=True, index=True)
    issn_l: Mapped[str | None] = mapped_column(String(40), index=True)


class JournalConfigurationRecord(RecordMixin, Base):
    __tablename__ = "journal_configurations"
    journal_id: Mapped[str | None] = mapped_column(String(255), index=True)
    is_active: Mapped[bool | None] = mapped_column(Boolean, index=True)


class AnalysisJobRecord(RecordMixin, Base):
    __tablename__ = "analysis_jobs"
    journal_id: Mapped[str | None] = mapped_column(String(255), index=True)
    configuration_id: Mapped[str | None] = mapped_column(String(255), index=True)
    status: Mapped[str | None] = mapped_column(String(40), index=True)


class JobArticleRecord(RecordMixin, Base):
    __tablename__ = "job_articles"
    job_id: Mapped[str | None] = mapped_column(String(255), index=True)
    journal_id: Mapped[str | None] = mapped_column(String(255), index=True)
    status: Mapped[str | None] = mapped_column(String(40), index=True)
    doi: Mapped[str | None] = mapped_column(String(500), index=True)


class ManuscriptEvaluationRecord(RecordMixin, Base):
    __tablename__ = "manuscript_evaluations"
    user_id: Mapped[str | None] = mapped_column(String(255), index=True)
    journal_id: Mapped[str | None] = mapped_column(String(255), index=True)
    status: Mapped[str | None] = mapped_column(String(40), index=True)
    compatibility_level: Mapped[str | None] = mapped_column(String(40), index=True)
    recommendation: Mapped[str | None] = mapped_column(String(60), index=True)
    overall_score: Mapped[float | None] = mapped_column(Float)


COLLECTION_MODELS: dict[str, Any] = {
    "users": UserRecord,
    "journals": JournalRecord,
    "journal_configurations": JournalConfigurationRecord,
    "analysis_jobs": AnalysisJobRecord,
    "job_articles": JobArticleRecord,
    "manuscript_evaluations": ManuscriptEvaluationRecord,
}


def _parse_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    except (TypeError, ValueError):
        return None


def _json_safe(value: Any) -> Any:
    if isinstance(value, datetime):
        return (value if value.tzinfo else value.replace(tzinfo=UTC)).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, Enum):
        return _json_safe(value.value)
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, bytes):
        import base64

        return base64.b64encode(value).decode("ascii")
    return value


def _projection_values(model: Any, payload: dict[str, Any]) -> dict[str, Any]:
    payload = _json_safe(payload)
    projected: dict[str, Any] = {"data": payload}
    for column in model.__table__.columns:
        name = column.name
        if name == "id":
            continue
        if name in ("created_at", "updated_at"):
            projected[name] = _parse_datetime(payload.get(name))
        elif name == "data":
            continue
        else:
            projected[name] = payload.get(name)
    return projected


def _record_payload(record: RecordMixin, fields: list[str] | None = None) -> dict[str, Any]:
    data = dict(record.data or {})
    data.setdefault("id", record.id)
    if fields is not None:
        data = {key: data[key] for key in fields if key in data}
        data["id"] = record.id
    return data


def init_database() -> None:
    Base.metadata.create_all(get_engine())


_engine = None


def get_engine():
    global _engine
    if _engine is None:
        _engine = create_engine(
            settings.DATABASE_URL,
            pool_pre_ping=True,
            pool_recycle=1800,
            pool_size=settings.DATABASE_POOL_SIZE,
            max_overflow=settings.DATABASE_MAX_OVERFLOW,
        )
    return _engine


def get_session() -> Session:
    return Session(get_engine())


def upsert_document(collection: str, doc_id: str, payload: dict[str, Any]) -> None:
    upsert_documents(collection, [(doc_id, payload)])


def upsert_documents(collection: str, documents: list[tuple[str, dict[str, Any]]]) -> None:
    if not documents:
        return
    model = COLLECTION_MODELS[collection]
    rows = []
    for doc_id, payload in documents:
        values = dict(payload)
        values.setdefault("id", str(doc_id))
        values["id"] = str(doc_id)
        values.setdefault("created_at", datetime.now(UTC).isoformat())
        values.setdefault("updated_at", values["created_at"])
        rows.append({"id": str(doc_id), **_projection_values(model, values)})
    with get_session() as session, session.begin():
        insert_fn: Any = pg_insert
        if session.get_bind().dialect.name == "sqlite":
            from sqlalchemy.dialects.sqlite import insert as sqlite_insert

            insert_fn = sqlite_insert
        statement = insert_fn(model).values(rows)
        update_values = {
            column.name: getattr(statement.excluded, column.name)
            for column in model.__table__.columns
            if column.name != "id"
        }
        statement = statement.on_conflict_do_update(index_elements=[model.id], set_=update_values)
        session.execute(statement)


@dataclass(frozen=True)
class FieldFilter:
    field_path: str
    op_string: str
    value: Any


class Snapshot:
    def __init__(self, record: RecordMixin, fields: list[str] | None = None):
        self.id = record.id
        self.exists = True
        self._data = _record_payload(record, fields)

    def to_dict(self) -> dict[str, Any]:
        return dict(self._data)


class CountValue:
    def __init__(self, value: int):
        self.value = value


class DocumentReference:
    def __init__(self, collection: PostgresCollection, doc_id: str):
        self.collection = collection
        self.id = str(doc_id)

    @property
    def model(self):
        return COLLECTION_MODELS[self.collection.name]

    def get(self) -> Snapshot | MissingSnapshot:
        with get_session() as session:
            record = session.get(self.model, self.id)
            return Snapshot(record) if record else MissingSnapshot(self.id)

    def set(self, data: dict[str, Any]) -> None:
        upsert_document(self.collection.name, self.id, data)

    def update(self, data: dict[str, Any]) -> None:
        with get_session() as session, session.begin():
            record = session.get(self.model, self.id)
            if record is None:
                raise KeyError(f"Document {self.id} not found in {self.collection.name}")
            payload = dict(record.data or {})
            payload.update(data)
            payload["id"] = self.id
            payload["updated_at"] = datetime.now(UTC).isoformat()
            for key, value in _projection_values(self.model, payload).items():
                setattr(record, key, value)

    def delete(self) -> None:
        with get_session() as session, session.begin():
            record = session.get(self.model, self.id)
            if record is not None:
                session.delete(record)


class MissingSnapshot:
    exists = False

    def __init__(self, doc_id: str):
        self.id = doc_id

    def to_dict(self):
        return None


class Query:
    def __init__(self, collection: PostgresCollection):
        self.collection = collection
        self.filters: list[FieldFilter] = []
        self.orders: list[tuple[str, bool]] = []
        self.limit_value: int | None = None
        self.offset_value = 0
        self.fields: list[str] | None = None
        self.count_only = False

    def _copy(self) -> Query:
        other = Query(self.collection)
        other.filters = list(self.filters)
        other.orders = list(self.orders)
        other.limit_value = self.limit_value
        other.offset_value = self.offset_value
        other.fields = self.fields
        other.count_only = self.count_only
        return other

    def where(self, *, filter: FieldFilter) -> Query:
        query = self._copy()
        query.filters.append(filter)
        return query

    def order_by(self, field: str, direction: str = "ASCENDING") -> Query:
        query = self._copy()
        query.orders.append((field, str(direction).upper() in ("DESC", "DESCENDING")))
        return query

    def limit(self, value: int) -> Query:
        query = self._copy()
        query.limit_value = max(0, int(value))
        return query

    def offset(self, value: int) -> Query:
        query = self._copy()
        query.offset_value = max(0, int(value))
        return query

    def select(self, fields: list[str]) -> Query:
        query = self._copy()
        query.fields = list(fields)
        return query

    def count(self) -> Query:
        query = self._copy()
        query.count_only = True
        return query

    def _field_expression(self, name: str):
        model = COLLECTION_MODELS[self.collection.name]
        if name in model.__table__.columns and name != "data":
            return getattr(model, name)
        return model.data[name].as_string()

    def _statement(self):
        model = COLLECTION_MODELS[self.collection.name]
        statement = select(func.count()) if self.count_only else select(model)
        statement = statement.select_from(model)
        for item in self.filters:
            column = self._field_expression(item.field_path)
            op = item.op_string
            if op in ("==", "="):
                statement = statement.where(column == item.value)
            elif op in ("!=", "<>"):
                statement = statement.where(column != item.value)
            elif op == "in":
                statement = statement.where(column.in_(item.value))
            elif op == "not-in":
                statement = statement.where(column.not_in(item.value))
            elif op == ">":
                statement = statement.where(column > item.value)
            elif op == ">=":
                statement = statement.where(column >= item.value)
            elif op == "<":
                statement = statement.where(column < item.value)
            elif op == "<=":
                statement = statement.where(column <= item.value)
            else:
                raise ValueError(f"Unsupported query operator: {op}")
        for field, descending in self.orders:
            column = self._field_expression(field)
            statement = statement.order_by(column.desc() if descending else column.asc())
        if self.offset_value:
            statement = statement.offset(self.offset_value)
        if self.limit_value is not None:
            statement = statement.limit(self.limit_value)
        return statement

    def stream(self):
        if self.count_only:
            return iter(self.get())
        with get_session() as session:
            records = session.scalars(self._statement()).all()
            snapshots = [Snapshot(row, self.fields) for row in records]
        return iter(snapshots)

    def get(self):
        if self.count_only:
            model = COLLECTION_MODELS[self.collection.name]
            statement = select(func.count()).select_from(model)
            for item in self.filters:
                column = self._field_expression(item.field_path)
                if item.op_string in ("==", "="):
                    statement = statement.where(column == item.value)
                elif item.op_string == "in":
                    statement = statement.where(column.in_(item.value))
                elif item.op_string == "!=":
                    statement = statement.where(column != item.value)
                else:
                    raise ValueError(f"Unsupported count operator: {item.op_string}")
            with get_session() as session:
                total = int(session.scalar(statement) or 0)
            return [[CountValue(total)]]
        return list(self.stream())


class PostgresCollection:
    def __init__(self, name: str):
        if name not in COLLECTION_MODELS:
            raise ValueError(f"Unknown application data table: {name}")
        self.name = name

    def document(self, doc_id: str | None = None) -> DocumentReference:
        return DocumentReference(self, doc_id or str(uuid.uuid4()))

    def where(self, *, filter: FieldFilter) -> Query:
        return Query(self).where(filter=filter)

    def order_by(self, field: str, direction: str = "ASCENDING") -> Query:
        return Query(self).order_by(field, direction)

    def limit(self, value: int) -> Query:
        return Query(self).limit(value)

    def offset(self, value: int) -> Query:
        return Query(self).offset(value)

    def select(self, fields: list[str]) -> Query:
        return Query(self).select(fields)

    def count(self) -> Query:
        return Query(self).count()

    def stream(self):
        return Query(self).stream()


class PostgresBatch:
    def __init__(self):
        self.operations: list[tuple[DocumentReference, dict[str, Any]]] = []

    def set(self, reference: DocumentReference, data: dict[str, Any]) -> None:
        self.operations.append((reference, dict(data)))

    def commit(self) -> None:
        with get_session() as session, session.begin():
            for reference, payload in self.operations:
                model = reference.model
                payload = dict(payload)
                payload.setdefault("created_at", datetime.now(UTC).isoformat())
                payload.setdefault("updated_at", payload["created_at"])
                payload["id"] = reference.id
                row = session.get(model, reference.id)
                values = _projection_values(model, payload)
                if row is None:
                    session.add(model(id=reference.id, **values))
                else:
                    for key, value in values.items():
                        setattr(row, key, value)
        self.operations.clear()


class PostgresClient:
    def collection(self, name: str) -> PostgresCollection:
        return PostgresCollection(name)

    def batch(self) -> PostgresBatch:
        return PostgresBatch()


_client = PostgresClient()


def get_postgres_client() -> PostgresClient:
    return _client
