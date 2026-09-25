from pydantic import BaseModel, Field


class ExemplarResponse(BaseModel):
    text: str
    article_title: str | None = None
    doi: str | None = None


class WarningResponse(BaseModel):
    id: str
    severity: str
    section: str
    title: str
    message: str
    exemplar: ExemplarResponse | None = None


class SentenceLengthComparison(BaseModel):
    user_median: float
    journal_median: float
    journal_p10: float
    journal_p90: float
    status: str


class VoicePersonComparison(BaseModel):
    user_passive_rate: float
    journal_passive_rate: float
    user_we_rate: float
    journal_we_rate: float


class FeatureComparison(BaseModel):
    sentence_length: SentenceLengthComparison | None = None
    voice_and_person: VoicePersonComparison | None = None
    additional: dict[str, dict[str, float | str]] = Field(default_factory=dict)


class ManuscriptCheckResult(BaseModel):
    suitability_score: float = Field(ge=0, le=100)
    rating_level: str
    summary: str
    section_scores: dict[str, float]
    feature_comparison: FeatureComparison
    warnings: list[WarningResponse] = Field(default_factory=list)
