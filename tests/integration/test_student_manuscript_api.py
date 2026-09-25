import uuid

from fastapi.testclient import TestClient

from app.modules.journals.models import Journal
from app.modules.nlp.schemas.article_features import SentenceLengthDistribution
from app.modules.nlp.schemas.style_profile import (
    ExemplarItem,
    SectionStyleProfile,
    StanceSummary,
    StyleProfile,
    VoiceAndPersonSummary,
)
from app.modules.student.service import StudentManuscriptService


def _journal(db_session):
    journal = Journal(openalex_id=f"S{uuid.uuid4()}", title="Target Journal")
    db_session.add(journal)
    db_session.commit()
    db_session.refresh(journal)
    return journal


def _profile(journal_id: uuid.UUID, move: str = "RESEARCH_GAP"):
    section = SectionStyleProfile(
        sentence_length_distribution=SentenceLengthDistribution(
            p10=4, p25=6, p50=8, p75=12, p90=20, mean=9, std_dev=3
        ),
        voice_and_person=VoiceAndPersonSummary(
            we_subject_share=0.1, passive_share=0.2, active_share=0.8
        ),
        stance=StanceSummary(hedge_rate_per_1k=10, booster_rate_per_1k=10),
        rhetorical_move_distribution={move: 1.0},
        exemplars=[
            ExemplarItem(
                feature=move,
                text="However, prior approaches remain limited.",
                article_title="A Real Journal Article",
                doi="10.1234/example",
                prevalence=1.0,
            )
        ],
    )
    return StyleProfile(
        journal_id=str(journal_id),
        journal_name="Target Journal",
        reference_corpus_id="ref",
        corpus_snapshot_id="snap",
        total_articles_analyzed=10,
        sections={"INTRO": section},
    )


def _check(client: TestClient, journal_id, text: str, filename="manuscript.txt", exemplars="false"):
    return client.post(
        "/api/v1/student/manuscript/check",
        files={"file": (filename, text.encode(), "text/plain")},
        data={"target_journal_id": str(journal_id), "include_exemplars": exemplars},
    )


def test_successful_manuscript_check(client, db_session, monkeypatch):
    journal = _journal(db_session)
    monkeypatch.setattr(
        StudentManuscriptService,
        "_load_style_profile",
        lambda db, target: _profile(target.id),
    )
    response = _check(client, journal.id, "Introduction\nHowever, prior approaches remain limited.")
    assert response.status_code == 200
    assert response.json()["message"] == "Manuscript suitability check completed."
    assert "suitability_score" in response.json()["data"]


def test_missing_target_journal(client):
    response = _check(client, uuid.uuid4(), "Introduction\nSome valid manuscript text.")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_unsupported_file_type(client, db_session):
    journal = _journal(db_session)
    response = _check(client, journal.id, "text", filename="manuscript.rtf")
    assert response.status_code == 400
    assert "Unsupported" in response.json()["error"]["message"]


def test_empty_manuscript(client, db_session):
    journal = _journal(db_session)
    response = _check(client, journal.id, "")
    assert response.status_code == 400
    assert "empty" in response.json()["error"]["message"].lower()


def test_missing_style_profile_data(client, db_session):
    journal = _journal(db_session)
    response = _check(client, journal.id, "Introduction\nReadable manuscript text.")
    assert response.status_code == 400
    assert "StyleProfile" in response.json()["error"]["message"]


def test_missing_required_rhetorical_move_warning(client, db_session, monkeypatch):
    journal = _journal(db_session)
    monkeypatch.setattr(StudentManuscriptService, "_load_style_profile", lambda db, target: _profile(target.id))
    response = _check(client, journal.id, "Introduction\nThis study presents a new method.")
    warnings = response.json()["data"]["warnings"]
    assert any(warning["id"] == "W-GAP-01" and warning["severity"] == "CRITICAL" for warning in warnings)


def test_sentence_length_warning(client, db_session, monkeypatch):
    journal = _journal(db_session)
    monkeypatch.setattr(StudentManuscriptService, "_load_style_profile", lambda db, target: _profile(target.id))
    long_sentence = "Introduction\n" + ("A very long manuscript sentence " * 15) + "."
    response = _check(client, journal.id, long_sentence)
    assert response.status_code == 200
    assert any(warning["id"] == "W-STYLE-01" for warning in response.json()["data"]["warnings"])


def test_score_rating_threshold_behavior():
    assert StudentManuscriptService._rating_level(90) == "EXCELLENT_ALIGNMENT"
    assert StudentManuscriptService._rating_level(70) == "MODERATE_ALIGNMENT"
    assert StudentManuscriptService._rating_level(69.9) == "SIGNIFICANT_DEVIATION"


def test_include_exemplars_true(client, db_session, monkeypatch):
    journal = _journal(db_session)
    monkeypatch.setattr(StudentManuscriptService, "_load_style_profile", lambda db, target: _profile(target.id))
    response = _check(client, journal.id, "Introduction\nThis study presents a new method.", exemplars="true")
    warning = next(warning for warning in response.json()["data"]["warnings"] if warning["id"] == "W-GAP-01")
    exemplar = warning["exemplar"]
    assert exemplar["article_title"] == "A Real Journal Article"
    assert exemplar["doi"] == "10.1234/example"


def test_include_exemplars_false(client, db_session, monkeypatch):
    journal = _journal(db_session)
    monkeypatch.setattr(StudentManuscriptService, "_load_style_profile", lambda db, target: _profile(target.id))
    response = _check(client, journal.id, "Introduction\nThis study presents a new method.")
    assert response.json()["data"]["warnings"][0]["exemplar"] is None


def test_endpoint_registration(client):
    assert "/api/v1/student/manuscript/check" in client.get("/openapi.json").json()["paths"]
