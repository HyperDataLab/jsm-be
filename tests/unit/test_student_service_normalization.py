"""
Unit test for StudentManuscriptService normalization and percentage calculations.
"""

from unittest.mock import MagicMock
import pytest
from app.modules.student.service import StudentManuscriptService
from app.modules.nlp.schemas.article_features import (
    ArticleFeatures,
    SectionFeatures,
    SentenceLengthDistribution,
)

def test_student_manuscript_service_percentage_normalization():
    """Verify that user_passive_rate and user_we_rate are 0-100% percentages, NOT decimal fractions."""
    mock_features = ArticleFeatures(
        article_id="art-test-123",
        sections={
            "Introduction": SectionFeatures(
                total_sentences=10,
                total_words=200,
                sentence_length=SentenceLengthDistribution(
                    p10=12.0, p25=15.0, p50=20.0, p75=24.0, p90=28.0, mean=20.0, std_dev=3.0
                ),
                passive_share=0.20,  # 20% passive sentences (ratio 0.0 - 1.0)
                active_share=0.80,
                impersonal_share=0.0,
                we_subject_share=0.038,  # 3.8% author voice (ratio 0.0 - 1.0)
                hedge_rate_per_1k=12.0,
                booster_rate_per_1k=4.0,
            ),
            "Methods": SectionFeatures(
                total_sentences=10,
                total_words=200,
                sentence_length=SentenceLengthDistribution(
                    p10=12.0, p25=15.0, p50=20.0, p75=24.0, p90=28.0, mean=20.0, std_dev=3.0
                ),
                passive_share=0.20,
                active_share=0.80,
                impersonal_share=0.0,
                we_subject_share=0.038,
                hedge_rate_per_1k=12.0,
                booster_rate_per_1k=4.0,
            ),
        }
    )

    # Mock parse and extract to return our known fixture
    original_parse = StudentManuscriptService.parse_manuscript
    from app.modules.nlp.services.feature_service import FeatureExtractorService
    original_extract = FeatureExtractorService.extract_features

    try:
        StudentManuscriptService.parse_manuscript = MagicMock(return_value=MagicMock())
        FeatureExtractorService.extract_features = MagicMock(return_value=mock_features)

        result = StudentManuscriptService.check_manuscript(
            file_bytes=b"Sample manuscript content for testing.",
            filename="sample.docx",
            target_journal_id="j-target-101",
            db=None,
        )

        vp = result.feature_comparison.voice_and_person
        assert vp is not None

        # Verify rates are in percentage format (20.0% and 3.8%), NOT decimal fractions (0.2 or 0.038)
        assert vp.user_passive_rate == 20.0
        assert vp.journal_passive_rate == 31.2
        assert vp.user_we_rate == 3.8
        assert vp.journal_we_rate == 3.8

        # Difference should be -11.2 percentage points
        diff = round(vp.user_passive_rate - vp.journal_passive_rate, 1)
        assert diff == -11.2

    finally:
        StudentManuscriptService.parse_manuscript = original_parse
        FeatureExtractorService.extract_features = original_extract
