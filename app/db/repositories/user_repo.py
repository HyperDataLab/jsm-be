from __future__ import annotations

import uuid
from typing import Any

from google.cloud.firestore_v1.base_query import FieldFilter

from app.db.repositories.base import BaseRepository, FirestoreDocument


class UserRepository(BaseRepository):
    def __init__(self):
        super().__init__("users")

    def get_by_email(self, email: str) -> FirestoreDocument | None:
        docs = list(
            self.collection.where(filter=FieldFilter("email", "==", email.lower().strip()))
            .limit(1)
            .stream()
        )
        if not docs:
            return None
        return FirestoreDocument(docs[0].to_dict(), doc_id=docs[0].id)

    def create_user(
        self,
        email: str,
        full_name: str,
        role: str = "USER",
        password_hash: str | None = None,
        is_active: bool = True,
        user_id: str | None = None,
    ) -> FirestoreDocument:
        uid = str(user_id or uuid.uuid4())
        data = {
            "email": email.lower().strip(),
            "full_name": full_name,
            "role": role,
            "password_hash": password_hash,
            "is_active": is_active,
        }
        return self.create(uid, data)

    def list_all(self) -> list[FirestoreDocument]:
        return [FirestoreDocument(doc.to_dict(), doc_id=doc.id) for doc in self.collection.stream()]


user_repo = UserRepository()
