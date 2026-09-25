from pydantic import BaseModel, Field

from app.modules.nlp.schemas.article_features import SentenceLengthDistribution


class VoiceAndPersonSummary(BaseModel):
    """
    Tỷ lệ tổng hợp về ngôi xưng và thể câu trên toàn bộ corpus của Journal.
    """

    we_subject_share: float = Field(..., description="Tỷ lệ trung bình câu có chủ ngữ 'We'")
    passive_share: float = Field(..., description="Tỷ lệ trung bình câu ở thể bị động")
    active_share: float = Field(..., description="Tỷ lệ trung bình câu ở thể chủ động")
    impersonal_share: float = Field(default=0.0, description="Tỷ lệ cấu trúc vô nhân xưng")


class StanceSummary(BaseModel):
    """
    Tần suất trung bình của lập trường học thuật (Stance) trên mỗi 1,000 từ.
    """

    hedge_rate_per_1k: float = Field(
        ..., description="Tần suất từ cẩn trọng (Hedge) trung bình / 1k từ"
    )
    booster_rate_per_1k: float = Field(
        ..., description="Tần suất từ khẳng định (Booster) trung bình / 1k từ"
    )
    reporting_verb_rate_per_1k: float = Field(
        default=0.0, description="Tần suất động từ trích dẫn / 1k từ"
    )


class KeyDistinctiveWord(BaseModel):
    """
    Từ vựng mang tính phong cách đặc trưng (đã vượt qua kiểm định Keyness và lọc nhiễu chủ đề).
    """

    word: str = Field(..., description="Từ hoặc lemma đặc trưng")
    log_likelihood: float = Field(..., description="Chỉ số Log-Likelihood (LL) đo độ dị biệt")
    log_ratio: float = Field(..., description="Chỉ số Log-Ratio (độ chênh lệch effect size)")
    p_value: float = Field(
        ..., description="Mức ý nghĩa thống kê p-value (sau hiệu chỉnh đa giả thuyết FDR)"
    )
    doc_coverage: float = Field(
        ..., description="Tỷ lệ bài báo trong corpus có chứa từ này (0.0 - 1.0)"
    )


class LexicalBundleProfile(BaseModel):
    """
    Cụm từ học thuật cố định đặc trưng (3-6 grams) so với Reference Corpus.
    """

    bundle: str = Field(..., description="Cụm từ (ví dụ: 'in this paper we propose')")
    length: int = Field(..., description="Số lượng từ trong cụm (3 đến 6)")
    frequency: int = Field(..., description="Số lần xuất hiện tuyệt đối")
    per_million: float = Field(..., description="Tần suất chuẩn hóa trên mỗi 1,000,000 từ")
    log_ratio: float = Field(..., description="Log-Ratio so với Reference Corpus")
    log_likelihood: float = Field(..., description="Chỉ số Log-Likelihood")
    p_value: float = Field(..., description="p-value của cụm từ")
    doc_coverage: float = Field(..., description="Tỷ lệ bài báo xuất hiện cụm từ")


class ExemplarItem(BaseModel):
    """
    Câu trích dẫn mẫu thực tế từ một bài báo thực tế trong Journal để làm bằng chứng cho Member 4.
    """

    feature: str = Field(
        ..., description="Đặc trưng tương ứng (ví dụ: RESEARCH_GAP, HIGH_HEDGE, WE_SUBJECT)"
    )
    text: str = Field(..., description="Câu văn mẫu trích xuất từ bài báo")
    article_title: str | None = Field(default=None, description="Tiêu đề bài báo nguồn")
    doi: str | None = Field(default=None, description="Mã DOI của bài báo nguồn xác thực")
    prevalence: float | None = Field(
        default=None, description="Tỷ lệ phổ biến của đặc trưng này trong Journal"
    )


class SectionStyleProfile(BaseModel):
    """
    Hồ sơ phong cách chuẩn mực của một Section (ví dụ: INTRO, METHOD...).
    """

    sentence_length_distribution: SentenceLengthDistribution = Field(
        ..., description="Phân phối chuẩn độ dài câu (P10, P25, P50, P75, P90, Mean)"
    )
    voice_and_person: VoiceAndPersonSummary = Field(..., description="Đặc trưng thể câu và ngôi kể")
    stance: StanceSummary = Field(..., description="Đặc trưng lập trường cẩn trọng / nhấn mạnh")
    key_distinctive_words: list[KeyDistinctiveWord] = Field(
        default_factory=list,
        description="Danh sách từ vựng phong cách đặc trưng (đạt chuẩn p < 0.01 và |Log-ratio| >= 1.0)",
    )
    lexical_bundles: list[LexicalBundleProfile] = Field(
        default_factory=list,
        description="Các cụm từ cố định đặc trưng (>= 10/triệu từ, doc_coverage >= 5%)",
    )
    rhetorical_move_distribution: dict[str, float] = Field(
        default_factory=dict,
        description="Phân phối xác suất các bước lập luận (ví dụ: BACKGROUND: 0.35, GAP: 0.25)",
    )
    exemplars: list[ExemplarItem] = Field(
        default_factory=list,
        description="Các câu mẫu trích xuất thực tế kèm DOI minh họa cho phong cách",
    )


class StyleProfile(BaseModel):
    """
    Hồ sơ phong cách chuẩn mực của cả Journal (Bàn giao cho Member 4).
    """

    journal_id: str = Field(..., description="Mã định danh tạp chí (ví dụ: ieee-tse)")
    journal_name: str | None = Field(default=None, description="Tên đầy đủ của tạp chí")
    reference_corpus_id: str = Field(
        ..., description="ID của Reference Corpus được dùng để đối chuẩn"
    )
    corpus_snapshot_id: str = Field(
        ..., description="ID phiên bản snapshot dữ liệu bài báo (ví dụ: snap-2021-2025)"
    )
    extractor_version: str = Field(
        default="v1.0", description="Phiên bản của NLP Feature Extractor"
    )
    total_articles_analyzed: int = Field(
        ..., description="Số lượng bài báo được tổng hợp (khuyến nghị >= 300)"
    )
    sections: dict[str, SectionStyleProfile] = Field(
        default_factory=dict,
        description="Chi tiết phong cách theo từng Section chuẩn (INTRO, METHOD, RESULT, DISC, CONCL...)",
    )
