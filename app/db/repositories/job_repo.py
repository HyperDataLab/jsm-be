from __future__ import annotations

import uuid
from typing import Any

from google.cloud.firestore_v1.base_query import FieldFilter

from app.db.repositories.base import BaseRepository, FirestoreDocument


class JobRepository(BaseRepository):
    def __init__(self):
        super().__init__("analysis_jobs")

    def list_jobs(
        self, journal_id: str | None = None, page: int = 1, per_page: int = 20
    ) -> tuple[list[FirestoreDocument], int]:
        if journal_id:
            query = self.collection.where(filter=FieldFilter("journal_id", "==", str(journal_id)))
            all_docs = [FirestoreDocument(d.to_dict(), doc_id=d.id) for d in query.stream()]
        else:
            all_docs = [FirestoreDocument(d.to_dict(), doc_id=d.id) for d in self.collection.stream()]

        # Sort descending by created_at
        all_docs.sort(key=lambda d: str(d.get("created_at", "")), reverse=True)
        total = len(all_docs)
        start = (page - 1) * per_page
        end = start + per_page
        return all_docs[start:end], total

    def get_latest_job_for_journal(self, journal_id: str) -> FirestoreDocument | None:
        query = self.collection.where(filter=FieldFilter("journal_id", "==", str(journal_id)))
        docs = [FirestoreDocument(d.to_dict(), doc_id=d.id) for d in query.stream()]
        if not docs:
            return None
        docs.sort(key=lambda d: str(d.get("created_at", "")), reverse=True)
        return docs[0]


job_repo = JobRepository()
