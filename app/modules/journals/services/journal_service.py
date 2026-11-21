import uuid
from typing import Any

from app.common.exceptions.http_exceptions import BadRequestException, NotFoundException
from app.core.config import settings
from app.core.offline import ensure_openalex_available
from app.db.repositories.base import FirestoreDocument
from app.db.repositories.journal_config_repo import journal_config_repo
from app.db.repositories.journal_repo import journal_repo
from app.modules.journals.schemas import (
    JournalConfigurationCreate,
    JournalConfigurationUpdate,
    JournalImportRequest,
)


class JournalService:
    @staticmethod
    def get_or_import_journal(req: JournalImportRequest) -> FirestoreDocument:
        journal = journal_repo.get_by_openalex_id(req.openalex_id)
        if journal:
            updated = False
            payload: dict[str, Any] = {}
            if req.works_count and (not journal.works_count or journal.works_count == 0):
                payload["works_count"] = req.works_count
                updated = True
            if req.cited_by_count and (not journal.cited_by_count or journal.cited_by_count == 0):
                payload["cited_by_count"] = req.cited_by_count
                updated = True
            if req.field and not journal.field:
                payload["field"] = req.field
                updated = True
            if updated:
                updated_j = journal_repo.update(str(journal.id), payload)
                if updated_j:
                    journal = updated_j
            return journal

        works_count = req.works_count
        cited_by_count = req.cited_by_count
        if (works_count == 0 or cited_by_count == 0) and req.issn_l:
            try:
                if settings.LOCAL_MODE:
                    ensure_openalex_available()
                import httpx

                url = f"https://api.openalex.org/sources?filter=issn:{req.issn_l}&mailto={settings.OPENALEX_EMAIL}"
                r = httpx.get(url, timeout=4.0)
                if r.status_code == 200:
                    results = r.json().get("results", [])
                    if results:
                        src_data = results[0]
                        works_count = works_count or src_data.get("works_count", 0)
                        cited_by_count = cited_by_count or src_data.get("cited_by_count", 0)
            except Exception:
                pass

        journal_id = str(uuid.uuid4())
        data = {
            "openalex_id": req.openalex_id,
            "title": req.title,
            "issn_l": req.issn_l,
            "issns": req.issns,
            "publisher": req.publisher,
            "homepage_url": req.homepage_url,
            "works_count": works_count,
            "cited_by_count": cited_by_count,
            "field": req.field,
        }
        return journal_repo.create(journal_id, data)

    @staticmethod
    def list_journals(page: int = 1, per_page: int = 20) -> tuple[list[FirestoreDocument], int]:
        return journal_repo.list_journals(page=page, per_page=per_page)

    @staticmethod
    def get_journal(journal_id: str | uuid.UUID) -> FirestoreDocument:
        journal = journal_repo.get_by_id(str(journal_id))
        if not journal:
            raise NotFoundException(f"Journal with ID {journal_id} not found")
        return journal

    @staticmethod
    def create_configuration(req: JournalConfigurationCreate) -> FirestoreDocument:
        journal_id = str(req.journal_id) if req.journal_id else None
        if not journal_id:
            if req.openalex_journal:
                journal = JournalService.get_or_import_journal(req.openalex_journal)
                journal_id = str(journal.id)
            else:
                raise BadRequestException(
                    "Either journal_id or openalex_journal details must be provided"
                )

        JournalService.get_journal(journal_id)

        config_id = str(uuid.uuid4())
        data = {
            "journal_id": journal_id,
            "domain": req.domain,
            "year_from": req.year_from,
            "year_to": req.year_to,
            "target_articles": req.target_articles,
            "reference_corpus_name": req.reference_corpus_name,
            "is_active": req.is_active,
        }
        return journal_config_repo.create(config_id, data)

    @staticmethod
    def list_configurations() -> list[FirestoreDocument]:
        docs = [
            FirestoreDocument(d.to_dict(), doc_id=d.id)
            for d in journal_config_repo.collection.stream()
        ]
        docs.sort(key=lambda x: str(x.get("created_at", "")), reverse=True)
        # Populate journal
        for doc in docs:
            j = journal_repo.get_by_id(str(doc.journal_id))
            doc.journal = j.to_dict() if j else None
        return docs

    @staticmethod
    def get_configuration(config_id: str | uuid.UUID) -> FirestoreDocument:
        config = journal_config_repo.get_by_id(str(config_id))
        if not config:
            raise NotFoundException(f"Configuration with ID {config_id} not found")
        j = journal_repo.get_by_id(str(config.journal_id))
        config.journal = j.to_dict() if j else None
        return config

    @staticmethod
    def update_configuration(
        config_id: str | uuid.UUID, req: JournalConfigurationUpdate
    ) -> FirestoreDocument:
        config = JournalService.get_configuration(config_id)
        update_data = req.model_dump(exclude_unset=True)
        updated = journal_config_repo.update(str(config.id), update_data)
        if not updated:
            raise NotFoundException(f"Configuration with ID {config_id} not found")
        return updated

    @staticmethod
    def delete_configuration(config_id: str | uuid.UUID) -> None:
        JournalService.get_configuration(config_id)  # Verify exists
        journal_config_repo.delete(str(config_id))
