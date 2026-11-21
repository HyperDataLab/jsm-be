"""SQLite-backed subset of the Firestore document API used by repositories."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from types import SimpleNamespace
from typing import Any

from sqlalchemy import Enum as SqlEnum
from sqlalchemy.orm import Session
from sqlalchemy.sql.sqltypes import DateTime, Uuid

from app.core.database import get_session_factory


def _models() -> dict[str, type]:
    from app.modules.journals.models import (
        AnalysisJob,
        JobArticle,
        Journal,
        JournalConfiguration,
    )
    from app.modules.student.models import ManuscriptEvaluation
    from app.modules.users.models import User

    return {
        "analysis_jobs": AnalysisJob,
        "job_articles": JobArticle,
        "journal_configurations": JournalConfiguration,
        "journals": Journal,
        "manuscript_evaluations": ManuscriptEvaluation,
        "users": User,
    }


def _columns(model: type) -> dict[str, Any]:
    return {column.key: column for column in model.__table__.columns}


def _coerce_value(column: Any, value: Any) -> Any:
    if value is None:
        return None
    if isinstance(column.type, Uuid) and isinstance(value, str):
        return uuid.UUID(value)
    if isinstance(column.type, DateTime) and isinstance(value, str):
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    if isinstance(column.type, SqlEnum) and not isinstance(value, Enum):
        enum_type = column.type.enum_class
        if enum_type is not None:
            try:
                return enum_type(value)
            except (TypeError, ValueError):
                return value
    return value


def _normalize_payload(model: type, doc_id: str, data: dict[str, Any]) -> dict[str, Any]:
    columns = _columns(model)
    payload: dict[str, Any] = {"id": doc_id}
    for key, value in data.items():
        column = columns.get(key)
        if column is not None:
            payload[key] = _coerce_value(column, value)
    id_column = columns["id"]
    payload["id"] = _coerce_value(id_column, doc_id)
    return payload


def _serialize_row(row: Any) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for column in row.__table__.columns:
        value = getattr(row, column.key)
        if isinstance(value, uuid.UUID):
            value = str(value)
        elif isinstance(value, Enum):
            value = value.value
        result[column.key] = value
    return result


class LocalSnapshot:
    def __init__(self, doc_id: str, data: dict[str, Any] | None):
        self.id = doc_id
        self.exists = data is not None
        self._data = data or {}

    def to_dict(self) -> dict[str, Any]:
        return dict(self._data) if self.exists else {}


class LocalDocumentStore:
    """Expose the repository operations over the per-user SQLite database."""

    def collection(self, collection_name: str) -> LocalCollection:
        return LocalCollection(collection_name)

    def batch(self) -> LocalWriteBatch:
        return LocalWriteBatch()


class LocalCollection:
    def __init__(self, collection_name: str):
        try:
            self.model = _models()[collection_name]
        except KeyError as exc:
            raise ValueError(f"No local SQLite model for collection '{collection_name}'.") from exc
        self.collection_name = collection_name

    def document(self, doc_id: str) -> LocalDocumentReference:
        return LocalDocumentReference(self, str(doc_id))

    def where(self, *, filter: Any) -> LocalQuery:
        return LocalQuery(self).where(filter=filter)

    def order_by(self, field_path: str, direction: str = "ASCENDING") -> LocalQuery:
        return LocalQuery(self).order_by(field_path, direction=direction)

    def offset(self, offset: int) -> LocalQuery:
        return LocalQuery(self).offset(offset)

    def limit(self, limit: int) -> LocalQuery:
        return LocalQuery(self).limit(limit)

    def select(self, field_paths: list[str]) -> LocalQuery:
        return LocalQuery(self).select(field_paths)

    def stream(self) -> list[LocalSnapshot]:
        return LocalQuery(self).stream()

    def count(self) -> LocalAggregationQuery:
        return LocalQuery(self).count()


class LocalQuery:
    def __init__(
        self,
        collection: LocalCollection,
        filters: tuple[tuple[str, str, Any], ...] = (),
        orders: tuple[tuple[str, str], ...] = (),
        offset: int = 0,
        limit: int | None = None,
    ):
        self.collection = collection
        self.filters = filters
        self.orders = orders
        self.offset_value = offset
        self.limit_value = limit

    def where(self, *, filter: Any) -> LocalQuery:
        field_path = getattr(filter, "field_path", None)
        op_string = getattr(filter, "op_string", None)
        if not isinstance(field_path, str) or not isinstance(op_string, str):
            raise TypeError("Local queries require a Firestore FieldFilter.")
        return LocalQuery(
            self.collection,
            self.filters + ((field_path, op_string, filter.value),),
            self.orders,
            self.offset_value,
            self.limit_value,
        )

    def order_by(self, field_path: str, direction: str = "ASCENDING") -> LocalQuery:
        return LocalQuery(
            self.collection,
            self.filters,
            self.orders + ((field_path, direction),),
            self.offset_value,
            self.limit_value,
        )

    def offset(self, offset: int) -> LocalQuery:
        return LocalQuery(
            self.collection,
            self.filters,
            self.orders,
            max(0, offset),
            self.limit_value,
        )

    def limit(self, limit: int) -> LocalQuery:
        return LocalQuery(
            self.collection,
            self.filters,
            self.orders,
            self.offset_value,
            max(0, limit),
        )

    def select(self, field_paths: list[str]) -> LocalQuery:
        # Existing repository callers only read selected values from to_dict();
        # loading the row is still local and keeps snapshot behavior consistent.
        return self

    def _build(self, session: Session):
        model = self.collection.model
        query = session.query(model)
        columns = _columns(model)
        operators = {
            "==": lambda column, value: column == value,
            "!=": lambda column, value: column != value,
            ">": lambda column, value: column > value,
            ">=": lambda column, value: column >= value,
            "<": lambda column, value: column < value,
            "<=": lambda column, value: column <= value,
            "in": lambda column, value: column.in_(value),
        }
        for field_path, op_string, raw_value in self.filters:
            column = columns.get(field_path)
            operation = operators.get(op_string)
            if column is None or operation is None:
                raise NotImplementedError(
                    f"Local query does not support filter {field_path!r} {op_string!r}."
                )
            value = _coerce_value(column, raw_value)
            query = query.filter(operation(getattr(model, field_path), value))

        for field_path, direction in reversed(self.orders):
            if field_path not in columns:
                raise ValueError(f"Unknown local query field '{field_path}'.")
            column = getattr(model, field_path)
            query = query.order_by(column.desc() if direction.upper() == "DESCENDING" else column)

        if self.offset_value:
            query = query.offset(self.offset_value)
        if self.limit_value is not None:
            query = query.limit(self.limit_value)
        return query

    def stream(self) -> list[LocalSnapshot]:
        with get_session_factory()() as session:
            rows = self._build(session).all()
            return [LocalSnapshot(str(row.id), _serialize_row(row)) for row in rows]

    def count(self) -> LocalAggregationQuery:
        return LocalAggregationQuery(self)


class LocalAggregationQuery:
    def __init__(self, query: LocalQuery):
        self.query = query

    def get(self) -> list[list[SimpleNamespace]]:
        with get_session_factory()() as session:
            count = self.query._build(session).count()
        return [[SimpleNamespace(value=count)]]


class LocalDocumentReference:
    def __init__(self, collection: LocalCollection, doc_id: str):
        self.collection = collection
        self.id = doc_id

    def get(self) -> LocalSnapshot:
        with get_session_factory()() as session:
            row = session.get(
                self.collection.model,
                _coerce_value(_columns(self.collection.model)["id"], self.id),
            )
            data = _serialize_row(row) if row is not None else None
        return LocalSnapshot(self.id, data)

    def set(self, data: dict[str, Any], merge: bool = False) -> None:
        model = self.collection.model
        payload = _normalize_payload(model, self.id, data)
        factory = get_session_factory()
        with factory.begin() as session:
            key = payload["id"]
            row = session.get(model, key)
            if row is None:
                session.add(model(**payload))
            else:
                for name, value in payload.items():
                    if name != "id" or merge:
                        setattr(row, name, value)

    def update(self, data: dict[str, Any]) -> None:
        model = self.collection.model
        payload = _normalize_payload(model, self.id, data)
        factory = get_session_factory()
        with factory.begin() as session:
            row = session.get(model, payload["id"])
            if row is None:
                raise KeyError(f"Document '{self.id}' does not exist.")
            for name, value in payload.items():
                if name != "id":
                    setattr(row, name, value)

    def delete(self) -> None:
        model = self.collection.model
        key = _coerce_value(_columns(model)["id"], self.id)
        factory = get_session_factory()
        with factory.begin() as session:
            row = session.get(model, key)
            if row is not None:
                session.delete(row)


class LocalWriteBatch:
    def __init__(self):
        self._writes: list[tuple[LocalDocumentReference, dict[str, Any]]] = []

    def set(self, reference: LocalDocumentReference, data: dict[str, Any]) -> None:
        self._writes.append((reference, data))

    def commit(self) -> None:
        factory = get_session_factory()
        with factory.begin() as session:
            for reference, data in self._writes:
                model = reference.collection.model
                payload = _normalize_payload(model, reference.id, data)
                row = session.get(model, payload["id"])
                if row is None:
                    session.add(model(**payload))
                else:
                    for name, value in payload.items():
                        if name != "id":
                            setattr(row, name, value)
            session.flush()
        self._writes.clear()
