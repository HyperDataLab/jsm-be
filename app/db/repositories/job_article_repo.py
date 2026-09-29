from __future__ import annotations

import uuid
from typing import Any

from app.db.postgres import FieldFilter
from app.db.repositories.base import BaseRepository, DatabaseRecord


class JobArticleRepository(BaseRepository):
    def __init__(self):
        super().__init__("job_articles")

    def list_by_job(self, job_id: str, status: str | None = None) -> list[DatabaseRecord]:
        query = self.collection.where(filter=FieldFilter("job_id", "==", str(job_id)))
        if status:
            query = query.where(filter=FieldFilter("status", "==", str(status)))
        return [DatabaseRecord(d.to_dict(), doc_id=d.id) for d in query.stream()]

    def count_by_job_and_status(self, job_id: str, status: str) -> int:
        query = (
            self.collection.where(filter=FieldFilter("job_id", "==", str(job_id)))
            .where(filter=FieldFilter("status", "==", str(status)))
            .count()
        )
        return int(query.get()[0][0].value)

    def list_by_journal(
        self, journal_id: str, status: str | None = None
    ) -> list[DatabaseRecord]:
        query = self.collection.where(filter=FieldFilter("journal_id", "==", str(journal_id)))
        if status:
            query = query.where(filter=FieldFilter("status", "==", str(status)))
        return [DatabaseRecord(d.to_dict(), doc_id=d.id) for d in query.stream()]

    def list_normalized_by_journal(
        self, journal_id: str, limit: int = 15
    ) -> list[DatabaseRecord]:
        query = (
            self.collection.where(filter=FieldFilter("journal_id", "==", str(journal_id)))
            .where(filter=FieldFilter("status", "==", "NORMALIZED"))
            .limit(limit)
        )
        return [DatabaseRecord(d.to_dict(), doc_id=d.id) for d in query.stream()]

    def count_by_journal_and_status(self, journal_id: str, status: str) -> int:
        query = (
            self.collection.where(filter=FieldFilter("journal_id", "==", str(journal_id)))
            .where(filter=FieldFilter("status", "==", str(status)))
            .count()
        )
        return int(query.get()[0][0].value)

    def get_seen_dois(self, job_id: str) -> set[str]:
        query = self.collection.where(filter=FieldFilter("job_id", "==", str(job_id)))
        # Only fetch doi field
        docs = query.select(["doi"]).stream()
        return {doc.to_dict().get("doi") for doc in docs if doc.to_dict().get("doi")}

    def create_batch(self, articles: list[dict[str, Any]], batch_size: int = 25) -> int:
        total = len(articles)
        if total == 0:
            return 0

        batch = self.db.batch()
        batch_count = 0
        saved = 0

        for item in articles:
            doc_id = str(item.get("id") or uuid.uuid4())
            data = dict(item)
            data["id"] = doc_id
            doc_ref = self.collection.document(doc_id)
            batch.set(doc_ref, data)
            batch_count += 1

            if batch_count >= batch_size:
                batch.commit()
                saved += batch_count
                batch = self.db.batch()
                batch_count = 0

        if batch_count > 0:
            batch.commit()
            saved += batch_count

        return saved


job_article_repo = JobArticleRepository()
