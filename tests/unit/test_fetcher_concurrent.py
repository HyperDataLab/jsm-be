import uuid
from unittest.mock import patch

from app.db.repositories.base import FirestoreDocument
from app.db.repositories.job_article_repo import job_article_repo
from app.modules.journals.models import ArticleStatus
from app.pipeline.stages.fetcher import FetcherStage


def test_fetcher_run_concurrent_success():
    job_id = str(uuid.uuid4())
    journal_id = str(uuid.uuid4())
    job = FirestoreDocument({"id": job_id, "journal_id": journal_id})

    articles = [
        FirestoreDocument(
            {
                "id": str(uuid.uuid4()),
                "job_id": job_id,
                "journal_id": journal_id,
                "doi": f"10.1234/test.{i}",
                "oa_url": f"https://example.com/pdf/{i}",
                "status": ArticleStatus.HARVESTED,
            }
        )
        for i in range(5)
    ]

    for a in articles:
        job_article_repo.create_with_id(str(a.id), a.to_dict())

    def mock_fetch(task, headers):
        return {
            "id": task["id"],
            "status": ArticleStatus.FETCHED,
            "raw_storage_path": f"raw/{task['journal_id']}/{task['doi']}.xml",
            "checksum": "mockhash123",
            "error_message": None,
        }

    with patch.object(FetcherStage, "_fetch_single_article", side_effect=mock_fetch):
        fetched = FetcherStage.run(job, articles=articles, max_workers=3)

    assert fetched == 5
    for a in articles:
        assert a.status == ArticleStatus.FETCHED
        assert a.checksum == "mockhash123"
        assert a.raw_storage_path is not None


def test_fetcher_run_partial_failure():
    job_id = str(uuid.uuid4())
    journal_id = str(uuid.uuid4())
    job = FirestoreDocument({"id": job_id, "journal_id": journal_id})

    articles = [
        FirestoreDocument(
            {
                "id": str(uuid.uuid4()),
                "job_id": job_id,
                "journal_id": journal_id,
                "doi": "10.1234/good",
                "oa_url": "https://example.com/good",
                "status": ArticleStatus.HARVESTED,
            }
        ),
        FirestoreDocument(
            {
                "id": str(uuid.uuid4()),
                "job_id": job_id,
                "journal_id": journal_id,
                "doi": "10.1234/bad",
                "oa_url": "https://example.com/bad",
                "status": ArticleStatus.HARVESTED,
            }
        ),
    ]

    for a in articles:
        job_article_repo.create_with_id(str(a.id), a.to_dict())

    def mock_fetch(task, headers):
        if "bad" in task["doi"]:
            return {
                "id": task["id"],
                "status": ArticleStatus.FAILED,
                "error_message": "403 Forbidden",
            }
        return {
            "id": task["id"],
            "status": ArticleStatus.FETCHED,
            "raw_storage_path": "raw/good.xml",
            "checksum": "abc",
            "error_message": None,
        }

    with patch.object(FetcherStage, "_fetch_single_article", side_effect=mock_fetch):
        fetched = FetcherStage.run(job, articles=articles, max_workers=2)

    assert fetched == 1
    assert articles[0].status == ArticleStatus.FETCHED
    assert articles[1].status == ArticleStatus.FAILED
    assert "403 Forbidden" in articles[1].error_message
