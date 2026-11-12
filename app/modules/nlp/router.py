from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from app.core.offline import ensure_openalex_available

from app.modules.nlp.schemas.article_features import ArticleFeatures
from app.modules.nlp.schemas.normalized_article import NormalizedArticle
from app.modules.nlp.schemas.style_profile import StyleProfile
from app.modules.nlp.services.feature_service import FeatureExtractorService
from app.modules.nlp.services.profile_builder import StyleProfileBuilder

router = APIRouter(prefix="/nlp", tags=["NLP Feature Extractor & Style Profile"])


class BuildProfileRequest(BaseModel):
    journal_id: str = Field(..., description="ID của tạp chí")
    journal_name: str | None = Field(default=None, description="Tên đầy đủ của tạp chí")
    articles: list[NormalizedArticle] = Field(
        ..., description="Danh sách các bài báo của tạp chí (khuyến nghị >= 300 bài)"
    )
    reference_corpus_id: str | None = Field(
        default="ref-general-academic-2024", description="ID của Reference Corpus"
    )
    corpus_snapshot_id: str | None = Field(
        default="snap-2024", description="ID snapshot của corpus"
    )


@router.post(
    "/extract-features",
    response_model=ArticleFeatures,
    summary="Trích xuất đặc trưng NLP của một bài báo đơn lẻ",
    description="Nhận NormalizedArticle từ Member 2 và trả về ArticleFeatures (độ dài câu phân vị P10..P90, voice, stance, bundles, rhetorical moves).",
)
def extract_article_features(article: NormalizedArticle) -> ArticleFeatures:
    ensure_openalex_available()
    try:
        return FeatureExtractorService.extract_features(article)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Lỗi khi trích xuất đặc trưng bài báo: {str(e)}",
        ) from e


@router.post(
    "/build-profile",
    response_model=StyleProfile,
    summary="Xây dựng Style Profile cho tạp chí và đối chuẩn Reference Corpus",
    description="Tổng hợp đặc trưng từ tập bài báo, tính Log-Likelihood, Log-Ratio, lọc nhiễu chủ đề, trích xuất Exemplars kèm DOI phục vụ Member 4.",
)
def build_journal_style_profile(request: BuildProfileRequest) -> StyleProfile:
    ensure_openalex_available()
    if not request.articles:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Danh sách bài báo không được để trống.",
        )
    try:
        return StyleProfileBuilder.build_profile(
            journal_id=request.journal_id,
            articles=request.articles,
            journal_name=request.journal_name,
            reference_corpus_id=request.reference_corpus_id,
            corpus_snapshot_id=request.corpus_snapshot_id,
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Lỗi khi xây dựng Style Profile: {str(e)}",
        ) from e
