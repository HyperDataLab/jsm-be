from pydantic import BaseModel, Field


class SentenceLengthDistribution(BaseModel):
    """
    Phân phối phân vị độ dài câu trong section (tính theo số từ).
    """

    p10: float = Field(..., description="Phân vị 10% (P10)")
    p25: float = Field(..., description="Phân vị 25% (P25)")
    p50: float = Field(..., description="Trung vị 50% (P50 - Median)")
    p75: float = Field(..., description="Phân vị 75% (P75)")
    p90: float = Field(..., description="Phân vị 90% (P90)")
    mean: float = Field(..., description="Giá trị trung bình (Mean)")
    std_dev: float = Field(default=0.0, description="Độ lệch chuẩn (Standard Deviation)")


class LexicalItem(BaseModel):
    """
    Đặc trưng từ vựng đơn lẻ trong section.
    """

    lemma: str = Field(..., description="Từ gốc sau khi lemmatization")
    freq: int = Field(..., description="Số lần xuất hiện tuyệt đối")
    per_10k: float = Field(..., description="Tần suất chuẩn hóa trên mỗi 10,000 từ")


class LexicalBundleItem(BaseModel):
    """
    Cụm từ học thuật cố định (n-gram 3-6 từ).
    """

    bundle: str = Field(..., description="Cụm n-gram (ví dụ: 'in this paper we')")
    count: int = Field(..., description="Số lần xuất hiện trong section")


class RhetoricalMoveItem(BaseModel):
    """
    Gán nhãn chức năng lập luận học thuật cho câu.
    """

    sentence_id: str = Field(..., description="Mã ID của câu (khớp với NormalizedArticle)")
    move: str = Field(
        ..., description="Nhãn lập luận (ví dụ: BACKGROUND, RESEARCH_GAP, OBJECTIVE...)"
    )
    confidence: float | None = Field(default=1.0, description="Độ tin cậy của mô hình phân loại")


class SectionFeatures(BaseModel):
    """
    Tập hợp đặc trưng của một Section cụ thể trong bài báo.
    """

    total_sentences: int = Field(default=0, description="Tổng số câu trong section")
    total_words: int = Field(default=0, description="Tổng số từ trong section")
    sentence_length: SentenceLengthDistribution = Field(..., description="Phân phối độ dài câu")
    we_subject_share: float = Field(..., description="Tỷ lệ câu có chủ ngữ là 'We' (0.0 - 1.0)")
    passive_share: float = Field(..., description="Tỷ lệ câu thể bị động (0.0 - 1.0)")
    active_share: float = Field(..., description="Tỷ lệ câu thể chủ động (0.0 - 1.0)")
    impersonal_share: float = Field(
        default=0.0,
        description="Tỷ lệ câu có cấu trúc vô nhân xưng (ví dụ: 'It has been shown...')",
    )
    hedge_rate_per_1k: float = Field(..., description="Tần suất từ cẩn trọng (Hedges) / 1,000 từ")
    booster_rate_per_1k: float = Field(
        ..., description="Tần suất từ khẳng định (Boosters) / 1,000 từ"
    )
    reporting_verb_rate_per_1k: float = Field(
        default=0.0, description="Tần suất động từ trích dẫn / 1,000 từ"
    )
    lexical_features: list[LexicalItem] = Field(
        default_factory=list, description="Top từ vựng đặc trưng"
    )
    bundles: list[LexicalBundleItem] = Field(
        default_factory=list, description="Các cụm từ cố định 3-6 grams"
    )
    rhetorical_moves: list[RhetoricalMoveItem] = Field(
        default_factory=list, description="Chuỗi lập luận từng câu"
    )


class ArticleFeatures(BaseModel):
    """
    Schema đầu ra phân tích đặc trưng của một bài báo đơn lẻ.
    """

    article_id: str = Field(..., description="Mã định danh bài báo")
    doi: str | None = Field(default=None, description="Mã DOI của bài báo")
    sections: dict[str, SectionFeatures] = Field(
        default_factory=dict,
        description="Bản đồ đặc trưng theo từng section (key: INTRO, METHOD, RESULT, DISC, CONCL...)",
    )
