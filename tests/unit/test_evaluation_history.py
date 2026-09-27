import pytest
from sqlalchemy.orm import Session

from app.core.exceptions import ForbiddenException
from app.modules.student.models import ManuscriptEvaluation
from app.modules.student.service import StudentManuscriptService
from app.modules.users.models import User


def create_mock_result(score=85.0):
    return {
        "suitability_score": score,
        "rating_level": "EXCELLENT",
        "summary": "Great",
        "section_scores": {"Introduction": score, "Methods": score},
        "feature_comparison": {
            "sentence_length": {
                "user_median": 20.0,
                "journal_median": 20.0,
                "status": "WITHIN_RANGE",
                "journal_p10": 15,
                "journal_p90": 25,
            },
            "voice_and_person": {
                "user_passive_rate": 20,
                "journal_passive_rate": 25,
                "user_we_rate": 2,
                "journal_we_rate": 3,
            },
            "additional": {},
        },
        "warnings": [
            {"id": "W1", "severity": "HIGH", "message": "Critical"},
            {"id": "W2", "severity": "MEDIUM", "message": "Moderate"},
        ],
    }


def test_save_evaluation(db_session: Session):
    user = User(email="test@user.com", full_name="Test User", role="USER")
    db_session.add(user)
    db_session.commit()

    result = create_mock_result(85.0)

    eval_record = StudentManuscriptService.save_evaluation(
        db=db_session,
        user_id=user.id,
        journal_id="123",
        journal_name="IEEE Access",
        file_name="paper.pdf",
        result=result,
    )

    assert eval_record.user_id == user.id
    assert eval_record.overall_score == 85.0
    assert eval_record.compatibility_level == "STRONG_MATCH"
    assert eval_record.recommendation == "MINOR_REVISION"
    assert eval_record.critical_mismatch_count == 1
    assert eval_record.journal_name == "IEEE Access"

    # Snapshot contains enriched properties
    snap = eval_record.result_snapshot
    assert snap["target_journal_title"] == "IEEE Access"
    assert snap["manuscript_file_name"] == "paper.pdf"


def test_list_evaluations_filters(db_session: Session):
    user1 = User(email="user1@x.com", full_name="U1")
    user2 = User(email="user2@x.com", full_name="U2")
    db_session.add_all([user1, user2])
    db_session.commit()

    # Add evaluations for User 1
    StudentManuscriptService.save_evaluation(
        db=db_session,
        user_id=user1.id,
        journal_id="J1",
        journal_name="Nature",
        file_name="nature.pdf",
        result=create_mock_result(90.0),
    )
    StudentManuscriptService.save_evaluation(
        db=db_session,
        user_id=user1.id,
        journal_id="J2",
        journal_name="Science",
        file_name="science.pdf",
        result=create_mock_result(60.0),
    )

    # Add evaluation for User 2
    StudentManuscriptService.save_evaluation(
        db=db_session,
        user_id=user2.id,
        journal_id="J1",
        journal_name="Nature",
        file_name="nature_u2.pdf",
        result=create_mock_result(80.0),
    )

    # Get evaluations for user 1
    res1 = StudentManuscriptService.list_evaluations(db=db_session, user_id=user1.id)
    assert res1["total"] == 2

    # Filter by search
    res_search = StudentManuscriptService.list_evaluations(
        db=db_session, user_id=user1.id, search="science"
    )
    assert res_search["total"] == 1
    assert res_search["items"][0].journal_name == "Science"

    # Filter by compatibility
    res_comp = StudentManuscriptService.list_evaluations(
        db=db_session, user_id=user1.id, compatibility="WEAK_MATCH"
    )
    assert res_comp["total"] == 1

    # Stats
    stats = StudentManuscriptService.get_evaluation_stats(db=db_session, user_id=user1.id)
    assert stats["total_evaluations"] == 2
    assert stats["strong_matches"] == 1
    assert stats["need_revision"] == 2
    assert stats["average_compatibility"] == 75.0


def test_evaluation_ownership(db_session: Session):
    user1 = User(email="o1@x.com", full_name="U1")
    user2 = User(email="o2@x.com", full_name="U2")
    db_session.add_all([user1, user2])
    db_session.commit()

    eval_record = StudentManuscriptService.save_evaluation(
        db=db_session,
        user_id=user1.id,
        journal_id="J1",
        journal_name="Nature",
        file_name="nature.pdf",
        result=create_mock_result(),
    )

    # User 1 can view
    detail = StudentManuscriptService.get_evaluation_detail(db_session, eval_record.id, user1.id)
    assert detail.id == eval_record.id

    # User 2 gets Forbidden
    with pytest.raises(ForbiddenException):
        StudentManuscriptService.get_evaluation_detail(db_session, eval_record.id, user2.id)

    with pytest.raises(ForbiddenException):
        StudentManuscriptService.delete_evaluation(db_session, eval_record.id, user2.id)

    # User 1 can delete
    assert StudentManuscriptService.delete_evaluation(db_session, eval_record.id, user1.id) is True
    assert db_session.query(ManuscriptEvaluation).filter_by(id=eval_record.id).first() is None
