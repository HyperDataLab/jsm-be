from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class SectionType(StrEnum):
    """
    Chuẩn hóa các phần chính trong bài báo khoa học (IMRAD format + ABS/CONCL/BG).
    """

    ABS = "ABS"  # Abstract (Tóm tắt)
    INTRO = "INTRO"  # Introduction (Mở đầu / Tổng quan)
    BG = "BG"  # Background / Related Work (Bối cảnh / Nghiên cứu liên quan)
    METHOD = "METHOD"  # Methodology / Materials and Methods (Phương pháp)
    RESULT = "RESULT"  # Results / Findings (Kết quả thực nghiệm)
    DISC = "DISC"  # Discussion (Thảo luận)
    CONCL = "CONCL"  # Conclusion / Future Work (Kết luận)
    OTHER = "OTHER"  # Các phần phụ (Acknowledgements, Appendix,...)


class Sentence(BaseModel):
    """
    Biểu diễn một câu đã được tách trong section.
    """

    sentence_id: str = Field(
        ..., description="ID định danh duy nhất của câu trong bài báo, ví dụ: s001"
    )
    text: str = Field(..., description="Văn bản gốc đầy đủ của câu")
    tokens: list[str] | None = Field(
        default=None, description="Danh sách các token/từ sau khi tách từ (tùy chọn)"
    )

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "sentence_id": "s001",
                "text": "In this paper, we propose a novel deep learning framework for code smell detection.",
                "tokens": [
                    "In",
                    "this",
                    "paper",
                    ",",
                    "we",
                    "propose",
                    "a",
                    "novel",
                    "deep",
                    "learning",
                    "framework",
                    "for",
                    "code",
                    "smell",
                    "detection",
                    ".",
                ],
            }
        }
    )


class Section(BaseModel):
    """
    Biểu diễn một phân đoạn (section) trong bài báo.
    """

    type: SectionType = Field(..., description="Loại phân đoạn đã được chuẩn hóa")
    title: str | None = Field(default=None, description="Tiêu đề gốc của section trong bài báo")
    original_title: str | None = Field(
        default=None, description="Tiêu đề gốc bóc tách từ PDF/JATS XML (từ Member 2)"
    )
    sentences: list[Sentence] = Field(
        default_factory=list, description="Danh sách các câu thuộc section này"
    )

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "type": "INTRO",
                "title": "1. Introduction",
                "original_title": "1. Introduction and Background",
                "sentences": [
                    {
                        "sentence_id": "s001",
                        "text": "Software maintenance accounts for the majority of software lifecycle costs.",
                        "tokens": [
                            "Software",
                            "maintenance",
                            "accounts",
                            "for",
                            "the",
                            "majority",
                            "of",
                            "software",
                            "lifecycle",
                            "costs",
                            ".",
                        ],
                    }
                ],
            }
        }
    )


class NormalizedArticle(BaseModel):
    """
    Schema chuẩn Data Contract giữa Member 2 (Data Pipeline) và Member 3 (NLP Feature Extractor).
    """

    article_id: str = Field(..., description="Mã định danh duy nhất của bài báo trong hệ thống")
    doi: str | None = Field(default=None, description="Mã định danh DOI của bài báo")
    title: str | None = Field(default=None, description="Tiêu đề bài báo")
    journal_id: str | None = Field(default=None, description="ID hoặc slug của Journal xuất bản")
    journal_name: str | None = Field(
        default=None,
        description="Tên tạp chí khoa học (ví dụ: IEEE Transactions on Software Engineering)",
    )
    publication_year: int | None = Field(default=None, description="Năm xuất bản")
    year: int | None = Field(default=None, description="Năm xuất bản (từ Member 2 data pipeline)")
    authors: list[str] = Field(
        default_factory=list, description="Danh sách tên các tác giả (hỗ trợ kiểm tra tác giả bias)"
    )
    sections: list[Section] = Field(
        default_factory=list, description="Danh sách các sections đã bóc tách"
    )

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "article_id": "art-ieee-2024-001",
                "doi": "10.1109/TSE.2024.1234567",
                "title": "Automated Code Review via Contrastive Learning",
                "journal_id": "ieee-tse",
                "journal_name": "IEEE Transactions on Software Engineering",
                "publication_year": 2024,
                "authors": ["John Doe", "Jane Smith"],
                "sections": [
                    {
                        "type": "INTRO",
                        "title": "1. Introduction",
                        "sentences": [
                            {
                                "sentence_id": "s001",
                                "text": "This study investigates software engineering practices in modern DevOps.",
                                "tokens": [
                                    "This",
                                    "study",
                                    "investigates",
                                    "software",
                                    "engineering",
                                    "practices",
                                    "in",
                                    "modern",
                                    "DevOps",
                                    ".",
                                ],
                            }
                        ],
                    }
                ],
            }
        }
    )
