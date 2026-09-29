from __future__ import annotations

from app.db.repositories.base import BaseRepository, DatabaseRecord
from app.db.postgres import FieldFilter


class JournalConfigRepository(BaseRepository):
    def __init__(self):
        super().__init__("journal_configurations")

    def get_by_journal_id(self, journal_id: str) -> list[DatabaseRecord]:
        docs = list(
            self.collection.where(filter=FieldFilter("journal_id", "==", str(journal_id))).stream()
        )
        return [DatabaseRecord(d.to_dict(), doc_id=d.id) for d in docs]

    def get_active_configuration(self, journal_id: str) -> DatabaseRecord | None:
        docs = self.get_by_journal_id(journal_id)
        for doc in docs:
            if doc.get("is_active"):
                return doc
        return docs[0] if docs else None


journal_config_repo = JournalConfigRepository()
