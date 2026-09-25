import json
from pathlib import Path

import pytest

from app.modules.nlp.schemas import (
    ArticleFeatures,
    NormalizedArticle,
    StyleProfile,
)
from app.modules.nlp.services import (
    FeatureExtractorService,
    StyleProfileBuilder,
)

SAMPLE_JSON_PATH = Path(__file__).parent / "sample_normalized_article.json"


@pytest.fixture
def sample_article() -> NormalizedArticle:
    with open(SAMPLE_JSON_PATH, encoding="utf-8") as f:
        data = json.load(f)
    return NormalizedArticle.model_validate(data)


def test_normalized_article_schema(sample_article):
    assert sample_article.article_id == "art-sample-001"
    assert sample_article.doi == "10.1109/TSE.2024.9998888"
    assert len(sample_article.sections) == 5
    assert len(sample_article.authors) == 3


def test_feature_extractor_service(sample_article):
    features = FeatureExtractorService.extract_features(sample_article)
    assert isinstance(features, ArticleFeatures)
    assert features.article_id == sample_article.article_id
    assert "INTRO" in features.sections
    assert "METHOD" in features.sections
    assert "DISC" in features.sections

    intro = features.sections["INTRO"]
    assert intro.sentence_length.p50 > 0
    assert intro.sentence_length.mean > 0
    assert 0.0 <= intro.we_subject_share <= 1.0
    assert 0.0 <= intro.passive_share <= 1.0
    assert 0.0 <= intro.active_share <= 1.0
    assert len(intro.rhetorical_moves) == intro.total_sentences

    # Check rhetorical move tagging
    moves = [m.move for m in intro.rhetorical_moves]
    assert "RESEARCH_GAP" in moves
    assert "CONTRIBUTION" in moves


def test_style_profile_builder(sample_article):
    profile = StyleProfileBuilder.build_profile(
        journal_id="ieee-tse",
        articles=[sample_article, sample_article],
        journal_name="IEEE Transactions on Software Engineering",
    )
    assert isinstance(profile, StyleProfile)
    assert profile.journal_id == "ieee-tse"
    assert profile.total_articles_analyzed == 2
    assert "INTRO" in profile.sections

    intro_profile = profile.sections["INTRO"]
    assert intro_profile.sentence_length_distribution.p50 > 0
    assert intro_profile.voice_and_person.active_share > 0
    assert len(intro_profile.exemplars) > 0

    # Ensure DOI is attached to exemplar
    exemplar = intro_profile.exemplars[0]
    assert exemplar.doi == sample_article.doi
    assert len(exemplar.text) > 0


def test_matching_with_member2_output():
    """
    Kiểm tra tính tương thích và matching 100% giữa output của Member 2
    (NormalizerStage) và Input Schema của Member 3 (NormalizedArticle).
    """
    member2_output = {
        "article_id": "12345",
        "doi": "10.1145/3611643.3616265",
        "title": "A Systematic Study on Data Pipelines for NLP",
        "year": 2025,
        "sections": [
            {
                "type": "BG",
                "original_title": "2. Background and Related Work",
                "sentences": [
                    {
                        "sentence_id": "s_0001",
                        "text": "Previous work in automated defect prediction relied on handcrafted metrics.",
                        "tokens": [
                            "Previous",
                            "work",
                            "in",
                            "automated",
                            "defect",
                            "prediction",
                            "relied",
                            "on",
                            "handcrafted",
                            "metrics",
                            ".",
                        ],
                    }
                ],
            },
            {
                "type": "METHOD",
                "original_title": "3. Methodology and Architecture",
                "sentences": [
                    {
                        "sentence_id": "s_0002",
                        "text": "The pipeline was evaluated on 500 open-access articles from Crossref.",
                        "tokens": [
                            "The",
                            "pipeline",
                            "was",
                            "evaluated",
                            "on",
                            "500",
                            "open-access",
                            "articles",
                            "from",
                            "Crossref",
                            ".",
                        ],
                    }
                ],
            },
        ],
    }

    # 1. Member 3 parse dữ liệu từ Member 2
    article = NormalizedArticle.model_validate(member2_output)
    assert article.article_id == "12345"
    assert article.year == 2025
    assert article.sections[0].type.value == "BG"
    assert article.sections[0].original_title == "2. Background and Related Work"

    # 2. Member 3 trích xuất đặc trưng NLP
    features = FeatureExtractorService.extract_features(article)
    assert "BG" in features.sections
    assert "METHOD" in features.sections
    assert features.sections["METHOD"].passive_share == 1.0  # Nhận diện 'was evaluated'
    assert features.sections["BG"].rhetorical_moves[0].move == "BACKGROUND"
