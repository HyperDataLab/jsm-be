import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.common.exceptions.http_exceptions import BadRequestException, NotFoundException
from app.modules.journals.models import ArticleStatus, JobArticle, Journal, JournalConfiguration
from app.modules.nlp.schemas.normalized_article import NormalizedArticle
from app.modules.nlp.schemas.style_profile import StyleProfile
from app.modules.nlp.services.profile_builder import StyleProfileBuilder
from app.modules.journals.schemas import (
    JournalConfigurationCreate,
    JournalConfigurationUpdate,
    JournalImportRequest,
)


class JournalService:
    @staticmethod
    def get_style_profile(db: Session, journal: Journal) -> StyleProfile:
        rows = db.scalars(
            select(JobArticle).where(
                JobArticle.journal_id == journal.id,
                JobArticle.status == ArticleStatus.NORMALIZED,
            )
        ).all()
        articles = []
        for row in rows:
            if not row.normalized_data:
                continue
            try:
                articles.append(NormalizedArticle.model_validate(row.normalized_data))
            except Exception:
                continue
        if not articles:
            raise BadRequestException(
                "No normalized journal articles are available to build a StyleProfile"
            )
        return StyleProfileBuilder.build_profile(
            journal_id=str(journal.id),
            journal_name=journal.title,
            articles=articles,
        )

    @staticmethod
    def list_available_target_journals(db: Session) -> list[dict]:
        journals = db.scalars(select(Journal).order_by(Journal.title)).all()
        available = []
        for journal in journals:
            try:
                profile = JournalService.get_style_profile(db, journal)
            except BadRequestException:
                continue

            section = profile.sections.get("INTRO") or next(iter(profile.sections.values()), None)
            if section is None:
                continue
            required_moves = sorted(
                {
                    move
                    for profile_section in profile.sections.values()
                    for move, prevalence in profile_section.rhetorical_move_distribution.items()
                    if prevalence >= 0.70
                }
            )
            available.append(
                {
                    "id": journal.id,
                    "title": journal.title,
                    "name": journal.title,
                    "issn": journal.issn_l,
                    "issn_l": journal.issn_l,
                    "issns": journal.issns,
                    "publisher": journal.publisher,
                    "style_profile_available": True,
                    "total_articles_analyzed": profile.total_articles_analyzed,
                    "median_sentence_length": section.sentence_length_distribution.p50,
                    "passive_voice_rate": section.voice_and_person.passive_share,
                    "we_subject_rate": section.voice_and_person.we_subject_share,
                    "required_rhetorical_moves": required_moves,
                }
            )
        return available
    @staticmethod
    def get_or_import_journal(db: Session, req: JournalImportRequest) -> Journal:
        stmt = select(Journal).where(Journal.openalex_id == req.openalex_id)
        journal = db.scalar(stmt)
        if journal:
            return journal

        journal = Journal(
            openalex_id=req.openalex_id,
            title=req.title,
            issn_l=req.issn_l,
            issns=req.issns,
            publisher=req.publisher,
            homepage_url=req.homepage_url,
            works_count=req.works_count,
            cited_by_count=req.cited_by_count,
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
