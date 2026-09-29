from __future__ import annotations

from google.cloud.firestore_v1.base_query import FieldFilter

from app.db.repositories.base import BaseRepository, FirestoreDocument


class JournalRepository(BaseRepository):
    def __init__(self):
        super().__init__("journals")

    def get_by_openalex_id(self, openalex_id: str) -> FirestoreDocument | None:
        docs = list(
            self.collection.where(filter=FieldFilter("openalex_id", "==", openalex_id))
            .limit(1)
            .stream()
        )
        if not docs:
            return None
        return FirestoreDocument(docs[0].to_dict(), doc_id=docs[0].id)

    def get_by_issn(self, issn: str) -> FirestoreDocument | None:
        docs = list(
            self.collection.where(filter=FieldFilter("issn_l", "==", issn))
            .limit(1)
            .stream()
        )
        if not docs:
            return None
        return FirestoreDocument(docs[0].to_dict(), doc_id=docs[0].id)

    def list_journals(
        self, page: int = 1, per_page: int = 20
    ) -> tuple[list[FirestoreDocument], int]:
        total = self.count()
        # Firestore ordering by title
        offset = (page - 1) * per_page
        query = self.collection.order_by("title").offset(offset).limit(per_page)
        docs = [FirestoreDocument(d.to_dict(), doc_id=d.id) for d in query.stream()]
        return docs, total

    def search_journals(
        self, query_str: str, page: int = 1, per_page: int = 20
    ) -> tuple[list[FirestoreDocument], int]:
        all_docs = [FirestoreDocument(d.to_dict(), doc_id=d.id) for d in self.collection.stream()]
        q_lower = query_str.lower().strip()
        matched = [
            d
            for d in all_docs
            if q_lower in str(d.get("title", "")).lower()
            or q_lower in str(d.get("publisher", "")).lower()
            or q_lower in str(d.get("issn_l", "")).lower()
        ]
        total = len(matched)
        start = (page - 1) * per_page
        end = start + per_page
        return matched[start:end], total


journal_repo = JournalRepository()
