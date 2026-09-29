from __future__ import annotations

from app.db.postgres import FieldFilter
from app.db.repositories.base import BaseRepository, DatabaseRecord


class JobRepository(BaseRepository):
    def __init__(self):
        super().__init__("analysis_jobs")

    def list_jobs(
        self, journal_id: str | None = None, page: int = 1, per_page: int = 20
    ) -> tuple[list[DatabaseRecord], int]:
        query = self.collection
        if journal_id:
            query = query.where(filter=FieldFilter("journal_id", "==", str(journal_id)))
        total = int(query.count().get()[0][0].value)
        docs = (
            query.order_by("created_at", direction="DESCENDING")
            .offset(max(0, page - 1) * per_page)
            .limit(per_page)
            .stream()
        )
        return [DatabaseRecord(d.to_dict(), doc_id=d.id) for d in docs], total

    def get_latest_job_for_journal(self, journal_id: str) -> DatabaseRecord | None:
        query = (
            self.collection.where(filter=FieldFilter("journal_id", "==", str(journal_id)))
            .order_by("created_at", direction="DESCENDING")
            .limit(1)
        )
        docs = [DatabaseRecord(d.to_dict(), doc_id=d.id) for d in query.stream()]
        if not docs:
            return None
        return docs[0]


job_repo = JobRepository()
