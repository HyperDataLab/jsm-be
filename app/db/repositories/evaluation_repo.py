from __future__ import annotations

import uuid
from typing import Any

from google.cloud.firestore_v1.base_query import FieldFilter

from app.db.repositories.base import BaseRepository, FirestoreDocument


class EvaluationRepository(BaseRepository):
    def __init__(self):
        super().__init__("manuscript_evaluations")

    def list_by_user(
        self, user_id: str | None = None, page: int = 1, per_page: int = 20
    ) -> tuple[list[FirestoreDocument], int]:
        if user_id:
            query = self.collection.where(filter=FieldFilter("user_id", "==", str(user_id)))
            all_docs = [FirestoreDocument(d.to_dict(), doc_id=d.id) for d in query.stream()]
        else:
            all_docs = [FirestoreDocument(d.to_dict(), doc_id=d.id) for d in self.collection.stream()]

        all_docs.sort(key=lambda d: str(d.get("created_at", "")), reverse=True)
        total = len(all_docs)
        start = (page - 1) * per_page
        end = start + per_page
        return all_docs[start:end], total


evaluation_repo = EvaluationRepository()
