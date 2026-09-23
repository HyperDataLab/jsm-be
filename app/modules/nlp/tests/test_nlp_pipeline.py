import json
from pathlib import Path
import pytest

from app.modules.nlp.schemas import (
    NormalizedArticle,
    ArticleFeatures,
    StyleProfile,
)
from app.modules.nlp.services import (
    FeatureExtractorService,
    StyleProfileBuilder,
)

SAMPLE_JSON_PATH = Path(__file__).parent / "sample_normalized_article.json"


@pytest.fixture
def sample_article() -> NormalizedArticle:
    with open(SAMPLE_JSON_PATH, "r", encoding="utf-8") as f:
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
