"""
Unit tests for Closed-World Journal Recommendation Engine.
"""

import uuid

import pytest

from app.core.exceptions import BadRequestException, ForbiddenException
from app.db.repositories.evaluation_repo import evaluation_repo
from app.db.repositories.journal_config_repo import journal_config_repo
from app.db.repositories.journal_repo import journal_repo
from app.modules.student.service import StudentManuscriptService


def test_recommendations_empty_db_returns_empty_state():
    """Verify that an empty journal DB returns candidate_count=0 and empty list without inventing fake journals."""
    res = StudentManuscriptService.recommend_journals(
        file_bytes=b"Sample manuscript introduction text however there is a gap.",
        filename="paper.txt",
    )

    assert res["candidate_count"] == 0
    assert res["recommendations"] == []
    assert res["manuscript_name"] == "paper.txt"


def test_recommendations_strictly_closed_world_ranking_descending():
    """Verify recommendations contain ONLY existing journals, ranked descending by compatibility."""
    j1 = journal_repo.create(
        {
            "openalex_id": "S111",
            "title": "Journal of AI Research",
            "field": "Computer Science",
        }
    )
    journal_config_repo.create(
        {
            "journal_id": str(j1.id),
            "is_active": True,
            "domain": "AI",
        }
    )

    j2 = journal_repo.create(
        {
            "openalex_id": "S222",
            "title": "Transactions on Software Engineering",
            "field": "Software Engineering",
        }
    )
    journal_config_repo.create(
        {
            "journal_id": str(j2.id),
            "is_active": True,
            "domain": "SE",
        }
    )

    sample_text = (
        "Abstract\nThis is a test abstract.\n"
        "Introduction\nExisting methods have shown promise however a critical gap remains in robustness.\n"
        "Methods\nThe models were evaluated and trained using standard datasets.\n"
    )

    res = StudentManuscriptService.recommend_journals(
        file_bytes=sample_text.encode("utf-8"),
        filename="test_paper.txt",
    )

    # Must contain EXACTLY 2 candidates (the 2 in DB)
    assert res["candidate_count"] == 2
    assert len(res["recommendations"]) == 2

    recs = res["recommendations"]
    # Check ranking is descending by compatibility_score
    assert recs[0]["compatibility_score"] >= recs[1]["compatibility_score"]
    assert recs[0]["rank"] == 1
    assert recs[1]["rank"] == 2

    # Check only known journals appear
    journal_names = {r["journal_name"] for r in recs}
    assert journal_names == {"Journal of AI Research", "Transactions on Software Engineering"}

    # Dimensions are properly populated on 0-100 scale
    for r in recs:
        dims = r["dimensions"]
        for dim_name in (
            "structure",
            "sentence_style",
            "voice_and_person",
            "epistemic_style",
            "rhetorical_moves",
        ):
            assert 0.0 <= dims[dim_name] <= 100.0

        # Detailed check_result is ready for seamless View Comparison
        assert "suitability_score" in r["check_result"]
        assert "feature_comparison" in r["check_result"]


def test_recommendations_reuse_evaluation_history():
    """Verify that providing an evaluation_id reuses the stored snapshot without needing file upload."""
    eval_id = uuid.uuid4()
    user_id = str(uuid.uuid4())

    evaluation_repo.create_with_id(
        str(eval_id),
        {
            "user_id": user_id,
            "file_name": "reused_manuscript.pdf",
            "journal_name": "Initial Journal",
            "journal_id": "j-old",
            "overall_score": 85.0,
            "compatibility_level": "STRONG_MATCH",
            "recommendation": "READY",
            "result_snapshot": {
                "suitability_score": 85.0,
                "feature_comparison": {
                    "sentence_length": {"user_median": 19.5},
                    "voice_and_person": {"user_passive_rate": 22.0, "user_we_rate": 3.0},
                    "additional": {
                        "stance": {
                            "user_hedge_rate_per_1k": 12.0,
                            "user_booster_rate_per_1k": 4.5,
                        }
                    },
                },
                "warnings": [],
            },
        },
    )

    j1 = journal_repo.create(
        {
            "openalex_id": "S333",
            "title": "Journal of Systems",
            "field": "Computer Science",
        }
    )
    journal_config_repo.create(
        {
            "journal_id": str(j1.id),
            "is_active": True,
            "domain": "CS",
        }
    )

    res = StudentManuscriptService.recommend_journals(
        evaluation_id=eval_id,
        user_id=user_id,
    )

    assert res["manuscript_name"] == "reused_manuscript.pdf"
    assert res["candidate_count"] == 1
    assert res["recommendations"][0]["journal_name"] == "Journal of Systems"


def test_recommendations_user_ownership_forbidden():
    """Verify a user cannot reuse an evaluation belonging to a different user."""
    eval_id = uuid.uuid4()
    owner_user_id = str(uuid.uuid4())
    attacker_user_id = str(uuid.uuid4())

    evaluation_repo.create_with_id(
        str(eval_id),
        {
            "user_id": owner_user_id,
            "file_name": "secret_paper.pdf",
            "journal_name": "J1",
            "journal_id": "j1",
            "overall_score": 90.0,
            "compatibility_level": "STRONG_MATCH",
            "recommendation": "READY",
            "result_snapshot": {},
        },
    )

    with pytest.raises(ForbiddenException):
        StudentManuscriptService.recommend_journals(
            evaluation_id=eval_id,
            user_id=attacker_user_id,
        )


def test_recommendations_missing_inputs_bad_request():
    """Verify error when neither file nor evaluation_id is provided."""
    with pytest.raises(BadRequestException):
        StudentManuscriptService.recommend_journals(
            file_bytes=None,
            evaluation_id=None,
        )
