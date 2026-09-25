import uuid

from app.modules.journals.models import (
    AnalysisJob,
    ArticleStatus,
    JobArticle,
    Journal,
    JournalConfiguration,
    JobStatus,
)


def _add_available_journal(db_session):
    journal = Journal(
        openalex_id=f"available-{uuid.uuid4()}",
        title="Available Journal",
        issn_l="1234-5678",
        issns=["1234-5678", "8765-4321"],
        publisher="Example Publisher",
    )
    db_session.add(journal)
    db_session.flush()
    configuration = JournalConfiguration(
        journal_id=journal.id,
        domain="Software Engineering",
        target_articles=10,
    )
    db_session.add(configuration)
    db_session.flush()
    job = AnalysisJob(
        journal_id=journal.id,
        configuration_id=configuration.id,
        status=JobStatus.COMPLETED,
        current_step="COMPLETED",
        progress=100.0,
    )
    db_session.add(job)
    db_session.flush()
    db_session.add(
        JobArticle(
            job_id=job.id,
            journal_id=journal.id,
            doi="10.1234/available",
            title="A Journal Article",
            status=ArticleStatus.NORMALIZED,
            normalized_data={
                "article_id": "article-1",
                "title": "A Journal Article",
                "journal_id": str(journal.id),
                "sections": [
                    {
                        "type": "INTRO",
                        "title": "Introduction",
                        "sentences": [
                            {
                                "sentence_id": "s1",
                                "text": "However, prior approaches remain limited.",
                                "tokens": ["However", "prior", "approaches", "remain", "limited"],
                            },
                            {
                                "sentence_id": "s2",
                                "text": "In this paper, we propose a new method.",
                                "tokens": ["In", "this", "paper", "we", "propose", "a", "new", "method"],
                            },
                        ],
                    }
                ],
            },
        )
    )
    db_session.commit()
    return journal


def test_available_target_journals_is_public_and_returns_profile_summary(client, db_session):
    journal = _add_available_journal(db_session)

    response = client.get("/api/v1/journals/available-targets")

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["message"] == "Retrieved available target journals"
    assert len(body["data"]) == 1
    target = body["data"][0]
    assert target["id"] == str(journal.id)
    assert target["title"] == "Available Journal"
    assert target["name"] == "Available Journal"
    assert target["issn"] == "1234-5678"
    assert target["publisher"] == "Example Publisher"
    assert target["style_profile_available"] is True
    assert isinstance(target["median_sentence_length"], float)
    assert isinstance(target["passive_voice_rate"], float)
    assert isinstance(target["we_subject_rate"], float)
    assert isinstance(target["required_rhetorical_moves"], list)


def test_journals_without_normalized_profile_data_are_not_available(client, db_session):
    db_session.add(
        Journal(
            openalex_id=f"unavailable-{uuid.uuid4()}",
            title="Unavailable Journal",
        )
    )
    db_session.commit()

    response = client.get("/api/v1/journals/available-targets")

    assert response.status_code == 200
    assert response.json()["data"] == []
