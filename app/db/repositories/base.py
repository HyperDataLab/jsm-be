from __future__ import annotations

import logging
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

from app.db.postgres import get_postgres_client

logger = logging.getLogger("app.db.repositories")


class DatabaseRecord:
    """Mapping-style view of a record read from PostgreSQL."""

    def __init__(self, data: dict[str, Any], doc_id: str | None = None):
        super().__setattr__("_data", dict(data))
        if doc_id and "id" not in self._data:
            self._data["id"] = doc_id

    def __getattr__(self, name: str) -> Any:
        data = super().__getattribute__("_data")
        if name in data:
            return data[name]
        return None

    def __setattr__(self, name: str, value: Any) -> None:
        if name.startswith("_"):
            super().__setattr__(name, value)
        else:
            self._data[name] = value

    def __getitem__(self, key: str) -> Any:
        return self._data[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self._data[key] = value

    def __contains__(self, key: str) -> bool:
        return key in self._data

    def __iter__(self) -> Iterator[str]:
        return iter(self._data)

    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default)

    def to_dict(self) -> dict[str, Any]:
        return dict(self._data)

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__} id={self.get('id')}>"


class BaseRepository:
    """Base repository backed by the PostgreSQL data store."""

    collection_name: str

    def __init__(self, collection_name: str):
        self.collection_name = collection_name

    @property
    def db(self):
        return get_postgres_client()

    @property
    def collection(self):
        return self.db.collection(self.collection_name)

    def get_by_id(self, doc_id: str) -> DatabaseRecord | None:
        doc = self.collection.document(str(doc_id)).get()
        if not doc.exists:
            return None
        return DatabaseRecord(doc.to_dict(), doc_id=doc.id)

    def get(self, doc_id: str) -> DatabaseRecord | None:
        return self.get_by_id(doc_id)

    def create(
        self, data_or_id: str | dict[str, Any], data: dict[str, Any] | None = None
    ) -> DatabaseRecord:
        import uuid

        if isinstance(data_or_id, dict):
            payload = dict(data_or_id)
            doc_id = str(payload.get("id") or uuid.uuid4())
        else:
            doc_id = str(data_or_id)
            payload = dict(data or {})

        payload["id"] = doc_id
        now_iso = datetime.now(UTC).isoformat()
        payload.setdefault("created_at", now_iso)
        payload.setdefault("updated_at", now_iso)
        self.collection.document(doc_id).set(payload)
        return DatabaseRecord(payload, doc_id=doc_id)

    def create_with_id(self, doc_id: str, data: dict[str, Any]) -> DatabaseRecord:
        return self.create(doc_id, data)

    def update(self, doc_id: str, data: dict[str, Any]) -> DatabaseRecord | None:
        payload = dict(data)
        payload["updated_at"] = datetime.now(UTC).isoformat()
        doc_ref = self.collection.document(str(doc_id))
        doc_ref.update(payload)
        return self.get_by_id(doc_id)

    def delete(self, doc_id: str) -> None:
        self.collection.document(str(doc_id)).delete()

    def count(self) -> int:
        return int(self.collection.count().get()[0][0].value)
