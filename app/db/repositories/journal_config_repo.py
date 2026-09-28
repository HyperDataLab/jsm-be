from __future__ import annotations

import uuid
from typing import Any

from google.cloud.firestore_v1.base_query import FieldFilter

from app.db.repositories.base import BaseRepository, FirestoreDocument


class JournalConfigRepository(BaseRepository):
    def __init__(self):
        super().__init__("journal_configurations")

    def get_by_journal_id(self, journal_id: str) -> list[FirestoreDocument]:
        docs = list(
            self.collection.where(filter=FieldFilter("journal_id", "==", str(journal_id))).stream()
        )
        return [FirestoreDocument(d.to_dict(), doc_id=d.id) for d in docs]

    def get_active_configuration(self, journal_id: str) -> FirestoreDocument | None:
        docs = self.get_by_journal_id(journal_id)
        for doc in docs:
            if doc.get("is_active"):
                return doc
        return docs[0] if docs else None


journal_config_repo = JournalConfigRepository()
