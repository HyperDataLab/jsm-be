import io
import re
import uuid
import zipfile
from statistics import mean
from xml.etree import ElementTree

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.common.exceptions.http_exceptions import BadRequestException, NotFoundException
from app.modules.journals.models import ArticleStatus, JobArticle, Journal
from app.modules.nlp.schemas.article_features import ArticleFeatures, SectionFeatures
from app.modules.nlp.schemas.normalized_article import (
    NormalizedArticle,
    Section,
    SectionType,
    Sentence,
)
from app.modules.nlp.schemas.style_profile import SectionStyleProfile, StyleProfile
from app.modules.nlp.services.feature_service import FeatureExtractorService
from app.modules.nlp.services.profile_builder import StyleProfileBuilder
from app.pipeline.grobid_client import grobid_client
from app.pipeline.stages.normalizer import NormalizerStage
from app.pipeline.stages.parser import ParserStage

from .schemas import (
    ExemplarResponse,
    FeatureComparison,
    ManuscriptCheckResult,
    SentenceLengthComparison,
    VoicePersonComparison,
    WarningResponse,
)

_SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt"}
_SECTION_RE = re.compile(
    r"^(abstract|introduction|background|related work|methods?|methodology|"
    r"materials and methods|results?|discussion|conclusion|limitations?)\s*$",
    re.IGNORECASE,
)


class StudentManuscriptService:
    @classmethod
    async def check_manuscript(
        cls,
        db: Session,
        filename: str | None,
        content: bytes,
        journal_id: uuid.UUID,
        include_exemplars: bool,
    ) -> ManuscriptCheckResult:
        journal = db.get(Journal, journal_id)
        if journal is None:
            raise NotFoundException(f"Journal with ID {journal_id} not found")
        if not content:
            raise BadRequestException("The manuscript is empty")

        normalized = await cls._parse_manuscript(filename, content)
        features = FeatureExtractorService.extract_features(normalized)
        if not features.sections:
            raise BadRequestException("The manuscript does not contain readable sections")

        profile = cls._load_style_profile(db, journal)
        return cls._compare(features, profile, include_exemplars)

    @classmethod
    async def _parse_manuscript(cls, filename: str | None, content: bytes) -> NormalizedArticle:
        extension = ""
        if filename:
            extension = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        if extension not in _SUPPORTED_EXTENSIONS:
            raise BadRequestException("Unsupported manuscript file type; use PDF, DOCX, or TXT")

        try:
            if extension == ".txt":
                text = content.decode("utf-8-sig")
                sections = cls._sections_from_text(text)
            elif extension == ".docx":
                text_sections = cls._sections_from_docx(content)
                sections = text_sections
            else:
                tei_xml = await grobid_client.parse_pdf_to_tei_xml(content)
                sections = ParserStage.parse_xml_structure(tei_xml)
        except BadRequestException:
            raise
        except Exception as exc:
            raise BadRequestException(f"Unable to parse manuscript: {exc}") from exc

        normalized_sections = []
        sentence_number = 1
        for raw_section in sections:
            section_type = NormalizerStage.map_section_type(raw_section.get("title", ""))
            try:
                normalized_type = SectionType(section_type)
            except ValueError:
                normalized_type = SectionType.OTHER
            sentences = []
            paragraphs = raw_section.get("paragraphs", [])
            for paragraph in paragraphs:
                for text in NormalizerStage.split_sentences(paragraph):
                    text = text.strip()
                    if len(text) < 2:
                        continue
                    sentences.append(
                        Sentence(
                            sentence_id=f"student-s{sentence_number:04d}",
                            text=text,
                            tokens=NormalizerStage.tokenize(text),
                        )
                    )
                    sentence_number += 1
            if sentences:
                normalized_sections.append(
                    Section(
                        type=normalized_type,
                        title=raw_section.get("title"),
                        original_title=raw_section.get("title"),
                        sentences=sentences,
                    )
                )

        if not normalized_sections:
            raise BadRequestException("The manuscript is empty or contains no readable text")
        return NormalizedArticle(
            article_id=f"student-{uuid.uuid4()}",
            sections=normalized_sections,
        )

    @staticmethod
    def _sections_from_text(text: str) -> list[dict]:
        lines = [line.strip() for line in text.splitlines()]
        sections: list[dict] = []
        current = {"title": "Introduction", "paragraphs": []}
        for line in lines:
            if not line:
                continue
            if _SECTION_RE.match(line) and len(line) < 80:
                if current["paragraphs"]:
                    sections.append(current)
                current = {"title": line, "paragraphs": []}
            else:
                current["paragraphs"].append(line)
        if current["paragraphs"]:
            sections.append(current)
        return sections

    @staticmethod
    def _sections_from_docx(content: bytes) -> list[dict]:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            xml_content = archive.read("word/document.xml")
        root = ElementTree.fromstring(xml_content)
        namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        sections: list[dict] = []
        current = {"title": "Introduction", "paragraphs": []}
        for paragraph in root.iter(namespace + "p"):
            text = "".join(node.text or "" for node in paragraph.iter(namespace + "t")).strip()
            if not text:
                continue
            style = paragraph.find("." + namespace + "pPr/" + namespace + "pStyle")
            style_name = style.get(namespace + "val", "") if style is not None else ""
            is_heading = style_name.lower().startswith("heading") or bool(_SECTION_RE.match(text))
            if is_heading and len(text) < 100:
                if current["paragraphs"]:
                    sections.append(current)
                current = {"title": text, "paragraphs": []}
            else:
                current["paragraphs"].append(text)
        if current["paragraphs"]:
            sections.append(current)
        return sections

    @staticmethod
    def _load_style_profile(db: Session, journal: Journal) -> StyleProfile:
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

    @classmethod
    def _compare(
        cls, features: ArticleFeatures, profile: StyleProfile, include_exemplars: bool
    ) -> ManuscriptCheckResult:
        warnings: list[WarningResponse] = []
        section_scores: dict[str, float] = {}
        all_penalties: list[float] = []
        comparison: FeatureComparison | None = None

        for section_name, user_section in features.sections.items():
            journal_section = profile.sections.get(section_name)
            if journal_section is None:
                section_scores[section_name] = 70.0
                continue
            penalties, section_warnings = cls._compare_section(
                section_name, user_section, journal_section, include_exemplars
            )
            warnings.extend(section_warnings)
            all_penalties.extend(penalties)
            section_scores[section_name] = round(max(0.0, 100.0 - sum(penalties)), 1)
            if comparison is None:
                comparison = cls._feature_comparison(user_section, journal_section)

        if comparison is None:
            comparison = FeatureComparison()
        score = round(max(0.0, min(100.0, 100.0 - (mean(all_penalties) if all_penalties else 0.0))), 1)
        rating = cls._rating_level(score)
        summary = f"The manuscript shows {rating.replace('_', ' ').lower()} with the target journal."
        return ManuscriptCheckResult(
            suitability_score=score,
            rating_level=rating,
            summary=summary,
            section_scores=section_scores,
            feature_comparison=comparison,
            warnings=warnings,
        )

    @staticmethod
    def _rating_level(score: float) -> str:
        if score >= 85:
            return "EXCELLENT_ALIGNMENT"
        if score >= 70:
            return "MODERATE_ALIGNMENT"
        return "SIGNIFICANT_DEVIATION"

    @classmethod
    def _compare_section(
        cls,
        section_name: str,
        user: SectionFeatures,
        journal: SectionStyleProfile,
        include_exemplars: bool,
    ) -> tuple[list[float], list[WarningResponse]]:
        penalties: list[float] = []
        warnings: list[WarningResponse] = []
        distribution = journal.sentence_length_distribution
        median = user.sentence_length.p50
        if median < distribution.p10 or median > distribution.p90:
            distance = min(abs(median - distribution.p10), abs(median - distribution.p90))
            span = max(distribution.p90 - distribution.p10, 1.0)
            penalties.append(min(25.0, 8.0 + 12.0 * distance / span))
            warnings.append(
                cls._warning(
                    "W-STYLE-01",
                    "HIGH",
                    section_name,
                    "Sentence Length Outside Journal Range",
                    f"The manuscript median sentence length ({median:.1f}) is outside the journal's expected P10-P90 range.",
                    journal,
                    "SENTENCE_LENGTH",
                    include_exemplars,
                )
            )
        elif median < distribution.p50 * 0.9 or median > distribution.p50 * 1.1:
            penalties.append(3.0)

        for feature_name, user_value, journal_value in (
            ("passive voice", user.passive_share, journal.voice_and_person.passive_share),
            ("We/person usage", user.we_subject_share, journal.voice_and_person.we_subject_share),
        ):
            if abs(user_value - journal_value) > 0.20:
                penalties.append(8.0)
                warnings.append(
                    cls._warning(
                        "W-STYLE-02",
                        "MEDIUM",
                        section_name,
                        f"Unusual {feature_name.title()}",
                        f"The manuscript rate ({user_value:.2f}) differs materially from the journal profile ({journal_value:.2f}).",
                        journal,
                        feature_name.upper().replace(" ", "_"),
                        include_exemplars,
                    )
                )

        for feature_name, user_value, journal_value in (
            ("hedge rate", user.hedge_rate_per_1k, journal.stance.hedge_rate_per_1k),
            ("booster rate", user.booster_rate_per_1k, journal.stance.booster_rate_per_1k),
        ):
            baseline = max(abs(journal_value), 1.0)
            if abs(user_value - journal_value) / baseline > 0.50:
                penalties.append(5.0)
                warnings.append(
                    cls._warning(
                        "W-STYLE-03",
                        "LOW",
                        section_name,
                        f"Unusual {feature_name.title()}",
                        f"The manuscript {feature_name} ({user_value:.2f}) differs materially from the journal profile ({journal_value:.2f}).",
                        journal,
                        feature_name.upper().replace(" ", "_"),
                        include_exemplars,
                    )
                )

        journal_moves = journal.rhetorical_move_distribution
        user_moves = {move.move for move in user.rhetorical_moves}
        for move, prevalence in journal_moves.items():
            if prevalence >= 0.70 and move not in user_moves:
                penalties.append(20.0)
                title = {
                    "RESEARCH_GAP": "Missing Research Gap",
                    "CONTRIBUTION": "Missing Contribution",
                }.get(move, f"Missing {move.replace('_', ' ').title()}")
                warnings.append(
                    cls._warning(
                        "W-GAP-01" if move == "RESEARCH_GAP" else "W-MOVE-01",
                        "CRITICAL",
                        section_name,
                        title,
                        f"The journal profile contains {move.replace('_', ' ').lower()} in {prevalence:.0%} of classified moves, but this manuscript section does not contain it.",
                        journal,
                        move,
                        include_exemplars,
                    )
                )
        return penalties, warnings

    @staticmethod
    def _feature_comparison(
        user: SectionFeatures, journal: SectionStyleProfile
    ) -> FeatureComparison:
        user_length = user.sentence_length
        journal_length = journal.sentence_length_distribution
        return FeatureComparison(
            sentence_length=SentenceLengthComparison(
                user_median=user_length.p50,
                journal_median=journal_length.p50,
                journal_p10=journal_length.p10,
                journal_p90=journal_length.p90,
                status=(
                    "TOO_SHORT"
                    if user_length.p50 < journal_length.p10
                    else "TOO_LONG"
                    if user_length.p50 > journal_length.p90
                    else "WITHIN_RANGE"
                ),
            ),
            voice_and_person=VoicePersonComparison(
                user_passive_rate=user.passive_share,
                journal_passive_rate=journal.voice_and_person.passive_share,
                user_we_rate=user.we_subject_share,
                journal_we_rate=journal.voice_and_person.we_subject_share,
            ),
            additional={
                "stance": {
                    "user_hedge_rate_per_1k": user.hedge_rate_per_1k,
                    "journal_hedge_rate_per_1k": journal.stance.hedge_rate_per_1k,
                    "user_booster_rate_per_1k": user.booster_rate_per_1k,
                    "journal_booster_rate_per_1k": journal.stance.booster_rate_per_1k,
                }
            },
        )

    @staticmethod
    def _warning(
        warning_id: str,
        severity: str,
        section: str,
        title: str,
        message: str,
        journal: SectionStyleProfile,
        feature: str,
        include_exemplar: bool,
    ) -> WarningResponse:
        exemplar = next((item for item in journal.exemplars if item.feature == feature), None)
        return WarningResponse(
            id=warning_id,
            severity=severity,
            section=section,
            title=title,
            message=message,
            exemplar=(
                ExemplarResponse(
                    text=exemplar.text,
                    article_title=exemplar.article_title,
                    doi=exemplar.doi,
                )
                if include_exemplar and exemplar
                else None
            ),
        )
