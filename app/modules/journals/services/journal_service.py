import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.common.exceptions.http_exceptions import BadRequestException, NotFoundException
from app.core.config import settings
from app.core.offline import ensure_openalex_available
from app.modules.journals.models import Journal, JournalConfiguration
from app.modules.journals.schemas import (
    JournalConfigurationCreate,
    JournalConfigurationUpdate,
    JournalImportRequest,
)


class JournalService:
    @staticmethod
    def get_or_import_journal(db: Session, req: JournalImportRequest) -> Journal:
        stmt = select(Journal).where(Journal.openalex_id == req.openalex_id)
        journal = db.scalar(stmt)
        if journal:
            updated = False
            if req.works_count and (not journal.works_count or journal.works_count == 0):
                journal.works_count = req.works_count
                updated = True
            if req.cited_by_count and (not journal.cited_by_count or journal.cited_by_count == 0):
                journal.cited_by_count = req.cited_by_count
                updated = True
            if req.field and not journal.field:
                journal.field = req.field
                updated = True
            if updated:
                db.commit()
                db.refresh(journal)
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

        journal = Journal(
            openalex_id=req.openalex_id,
            title=req.title,
            issn_l=req.issn_l,
            issns=req.issns,
            publisher=req.publisher,
            homepage_url=req.homepage_url,
            works_count=works_count,
            cited_by_count=cited_by_count,
            field=req.field,
        )
        db.add(journal)
        db.commit()
        db.refresh(journal)
        return journal

    @staticmethod
    def list_journals(db: Session, page: int = 1, per_page: int = 20) -> tuple[list[Journal], int]:
        total_val = db.scalar(select(func.count(Journal.id)))
        total: int = int(total_val) if total_val is not None else 0
        stmt = select(Journal).order_by(Journal.title).offset((page - 1) * per_page).limit(per_page)
        journals = list(db.scalars(stmt).all())
        return journals, total

    @staticmethod
    def get_journal(db: Session, journal_id: uuid.UUID) -> Journal:
        journal = db.get(Journal, journal_id)
        if not journal:
            raise NotFoundException(f"Journal with ID {journal_id} not found")
        return journal

    @staticmethod
    def create_configuration(db: Session, req: JournalConfigurationCreate) -> JournalConfiguration:
        journal_id = req.journal_id
        if not journal_id:
            if req.openalex_journal:
                journal = JournalService.get_or_import_journal(db, req.openalex_journal)
                journal_id = journal.id
            else:
                raise BadRequestException(
                    "Either journal_id or openalex_journal details must be provided"
                )

        # Check if journal exists
        JournalService.get_journal(db, journal_id)

        config = JournalConfiguration(
            journal_id=journal_id,
            domain=req.domain,
            year_from=req.year_from,
            year_to=req.year_to,
            target_articles=req.target_articles,
            reference_corpus_name=req.reference_corpus_name,
            is_active=req.is_active,
        )
        db.add(config)
        db.commit()
        db.refresh(config)
        return config

    @staticmethod
    def list_configurations(db: Session) -> list[JournalConfiguration]:
        stmt = (
            select(JournalConfiguration)
            .options(joinedload(JournalConfiguration.journal))
            .order_by(JournalConfiguration.created_at.desc())
        )
        return list(db.scalars(stmt).all())

    @staticmethod
    def get_configuration(db: Session, config_id: uuid.UUID) -> JournalConfiguration:
        stmt = (
            select(JournalConfiguration)
            .options(joinedload(JournalConfiguration.journal))
            .where(JournalConfiguration.id == config_id)
        )
        config = db.scalar(stmt)
        if not config:
            raise NotFoundException(f"Configuration with ID {config_id} not found")
        return config

    @staticmethod
    def update_configuration(
        db: Session, config_id: uuid.UUID, req: JournalConfigurationUpdate
    ) -> JournalConfiguration:
        config = JournalService.get_configuration(db, config_id)
        update_data = req.model_dump(exclude_unset=True)
        for key, value in update_data.items():
            setattr(config, key, value)
        db.commit()
        db.refresh(config)
        return config

    @staticmethod
    def delete_configuration(db: Session, config_id: uuid.UUID) -> None:
        config = JournalService.get_configuration(db, config_id)
        db.delete(config)
        db.commit()
