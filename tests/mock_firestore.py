from __future__ import annotations

from collections import namedtuple
from typing import Any

CountResult = namedtuple("CountResult", ["value"])


class MockDocumentSnapshot:
    def __init__(self, doc_id: str, data: dict[str, Any] | None):
        self.id = doc_id
        self._data = dict(data) if data is not None else None
        self.exists = data is not None

    def to_dict(self) -> dict[str, Any]:
        return dict(self._data or {})


class MockDocumentReference:
    def __init__(self, collection: MockCollectionReference, doc_id: str):
        self.collection = collection
        self.id = str(doc_id)

    def get(self) -> MockDocumentSnapshot:
        data = self.collection.store.get(self.id)
        return MockDocumentSnapshot(self.id, data)

    def set(self, data: dict[str, Any], merge: bool = False) -> None:
        payload = dict(data)
        if merge and self.id in self.collection.store:
            self.collection.store[self.id].update(payload)
        else:
            self.collection.store[self.id] = payload

    def update(self, data: dict[str, Any]) -> None:
        if self.id not in self.collection.store:
            self.collection.store[self.id] = {}
        self.collection.store[self.id].update(dict(data))

    def delete(self) -> None:
        self.collection.store.pop(self.id, None)


class MockQuery:
    def __init__(
        self,
        collection: MockCollectionReference,
        filters: list[tuple[str, str, Any]] | None = None,
        order_by_fields: list[tuple[str, bool]] | None = None,
        offset_val: int = 0,
        limit_val: int | None = None,
        select_fields: list[str] | None = None,
    ):
        self.collection = collection
        self.filters = list(filters or [])
        self.order_by_fields = list(order_by_fields or [])
        self.offset_val = offset_val
        self.limit_val = limit_val
        self.select_fields = select_fields

    def where(
        self, filter: Any = None, field: str | None = None, op: str | None = None, value: Any = None
    ) -> MockQuery:
        new_filters = list(self.filters)
        if filter is not None:
            # FieldFilter object with .field_path, .op_string, .value
            field_name = getattr(filter, "field_path", None)
            operator = getattr(filter, "op_string", "==")
            val = getattr(filter, "value", None)
            new_filters.append((field_name, operator, val))
        elif field and op:
            new_filters.append((field, op, value))
        return MockQuery(
            self.collection,
            new_filters,
            self.order_by_fields,
            self.offset_val,
            self.limit_val,
            self.select_fields,
        )

    def order_by(self, field: str, direction: Any = None) -> MockQuery:
        descending = (
            str(direction).upper().endswith("DESCENDING") or str(direction).lower() == "desc"
        )
        new_order = list(self.order_by_fields)
        new_order.append((field, descending))
        return MockQuery(
            self.collection,
            self.filters,
            new_order,
            self.offset_val,
            self.limit_val,
            self.select_fields,
        )

    def offset(self, n: int) -> MockQuery:
        return MockQuery(
            self.collection,
            self.filters,
            self.order_by_fields,
            n,
            self.limit_val,
            self.select_fields,
        )

    def limit(self, n: int) -> MockQuery:
        return MockQuery(
            self.collection,
            self.filters,
            self.order_by_fields,
            self.offset_val,
            n,
            self.select_fields,
        )

    def select(self, fields: list[str]) -> MockQuery:
        return MockQuery(
            self.collection,
            self.filters,
            self.order_by_fields,
            self.offset_val,
            self.limit_val,
            list(fields),
        )

    def _matches(self, doc_data: dict[str, Any]) -> bool:
        for field, op, val in self.filters:
            cur = doc_data.get(field)
            if op in ("==", "=") and cur != val:
                return False
            if op == "!=" and cur == val:
                return False
            if op == "in" and cur not in (val or []):
                return False
            if op == "not-in" and cur in (val or []):
                return False
            if op == ">" and not (cur is not None and cur > val):
                return False
            if op == "<" and not (cur is not None and cur < val):
                return False
            if op == ">=" and not (cur is not None and cur >= val):
                return False
            if op == "<=" and not (cur is not None and cur <= val):
                return False
        return True

    def stream(self) -> list[MockDocumentSnapshot]:
        matched = []
        for doc_id, data in list(self.collection.store.items()):
            if self._matches(data):
                if self.select_fields:
                    selected = {k: data[k] for k in self.select_fields if k in data}
                    matched.append(MockDocumentSnapshot(doc_id, selected))
                else:
                    matched.append(MockDocumentSnapshot(doc_id, data))

        for field, descending in reversed(self.order_by_fields):
            matched.sort(key=lambda d: str(d.to_dict().get(field, "")), reverse=descending)

        if self.offset_val:
            matched = matched[self.offset_val :]
        if self.limit_val is not None:
            matched = matched[: self.limit_val]

        return matched

    def count(self) -> MockCountQuery:
        return MockCountQuery(len(self.stream()))


class MockCountQuery:
    def __init__(self, count_val: int):
        self.count_val = count_val

    def get(self) -> list[list[CountResult]]:
        return [[CountResult(self.count_val)]]


class MockCollectionReference(MockQuery):
    def __init__(self, db: MockFirestoreClient, name: str):
        self.db = db
        self.name = name
        if name not in self.db.collections:
            self.db.collections[name] = {}
        self.store = self.db.collections[name]
        super().__init__(self)

    def document(self, doc_id: str | None = None) -> MockDocumentReference:
        import uuid

        did = str(doc_id) if doc_id else str(uuid.uuid4())
        return MockDocumentReference(self, did)


class MockBatch:
    def __init__(self, db: MockFirestoreClient):
        self.db = db
        self.operations: list[tuple[MockDocumentReference, dict[str, Any]]] = []

    def set(self, doc_ref: MockDocumentReference, data: dict[str, Any]) -> None:
        self.operations.append((doc_ref, data))

    def commit(self) -> None:
        for doc_ref, data in self.operations:
            doc_ref.set(data)
        self.operations.clear()


class MockFirestoreClient:
    def __init__(self):
        self.collections: dict[str, dict[str, dict[str, Any]]] = {}

    def collection(self, name: str) -> MockCollectionReference:
        return MockCollectionReference(self, name)

    def batch(self) -> MockBatch:
        return MockBatch(self)

    def clear(self) -> None:
        self.collections.clear()
