import uuid
from unittest.mock import MagicMock, patch

from app.db.repositories.job_article_repo import job_article_repo
from app.db.repositories.job_repo import job_repo
from app.db.repositories.journal_config_repo import journal_config_repo
from app.db.repositories.journal_repo import journal_repo
from app.modules.journals.models import ArticleStatus, JobStatus
from app.pipeline.runner import run_pipeline_for_job
from app.pipeline.stages.fetcher import FetcherStage
from app.pipeline.stages.harvester import HarvesterStage
from app.pipeline.stages.normalizer import NormalizerStage
from app.pipeline.stages.parser import ParserStage


def test_runner_chunked_execution():
    job_id = str(uuid.uuid4())
    journal_id = str(uuid.uuid4())
    config_id = str(uuid.uuid4())

    journal_repo.create_with_id(journal_id, {"title": "Test Journal"})
    journal_config_repo.create_with_id(config_id, {"journal_id": journal_id, "target_articles": 5})

    job_repo.create_with_id(
        job_id,
        {
            "journal_id": journal_id,
            "configuration_id": config_id,
            "status": JobStatus.PENDING,
            "current_step": "QUEUED",
            "progress": 0.0,
        },
    )

    articles = [
        {
            "id": str(uuid.uuid4()),
            "job_id": job_id,
            "journal_id": journal_id,
            "doi": f"10.1000/{i}",
            "title": f"Article {i}",
            "status": ArticleStatus.HARVESTED,
        }
        for i in range(5)
    ]
    job_article_repo.create_batch(articles)

    chunks_processed_fetcher = []
    chunks_processed_parser = []
    chunks_processed_normalizer = []

    def mock_fetch(job, articles=None, max_workers=5):
        chunks_processed_fetcher.append(len(articles) if articles else 0)
        return len(articles) if articles else 0

    def mock_parse(job, articles=None, *args, **kwargs):
        chunks_processed_parser.append(len(articles) if articles else 0)
        return len(articles) if articles else 0

    def mock_normalize(job, articles=None, *args, **kwargs):
        chunks_processed_normalizer.append(len(articles) if articles else 0)
        return len(articles) if articles else 0

    with (
        patch.object(HarvesterStage, "run", return_value=5),
        patch.object(FetcherStage, "run", side_effect=mock_fetch),
        patch.object(ParserStage, "run", side_effect=mock_parse),
        patch.object(NormalizerStage, "run", side_effect=mock_normalize),
        patch("app.pipeline.runner.settings.PIPELINE_CHUNK_SIZE", 2),
        patch("app.pipeline.runner.settings.PIPELINE_CONCURRENCY", 3),
        patch("app.pipeline.runner.settings.AUTO_CLEANUP_RAW_FILES", False),
    ):
        result = run_pipeline_for_job(job_id)

    assert result["status"] == "COMPLETED"
    assert result["harvested"] == 5
    assert result["fetched"] == 5
    assert result["parsed"] == 5
    assert result["normalized"] == 5

    # 5 articles with chunk_size 2 should yield chunks of sizes [2, 2, 1]
    assert chunks_processed_fetcher == [2, 2, 1]
    assert chunks_processed_parser == [2, 2, 1]
    assert chunks_processed_normalizer == [2, 2, 1]

    updated_job = job_repo.get(job_id)
    assert updated_job.status == JobStatus.COMPLETED
    assert updated_job.progress == 100.0
    assert updated_job.current_step == "COMPLETED"


def test_runner_zero_disk_cleanup():
    job_id = str(uuid.uuid4())
    journal_id = str(uuid.uuid4())
    config_id = str(uuid.uuid4())

    journal_repo.create_with_id(journal_id, {"title": "Test Journal"})
    journal_config_repo.create_with_id(config_id, {"journal_id": journal_id, "target_articles": 1})

    job_repo.create_with_id(
        job_id,
        {
            "journal_id": journal_id,
            "configuration_id": config_id,
            "status": JobStatus.PENDING,
            "current_step": "QUEUED",
            "progress": 0.0,
        },
    )

    articles = [
        {
            "id": str(uuid.uuid4()),
            "job_id": job_id,
            "journal_id": journal_id,
            "doi": "10.1000/1",
            "title": "Article 1",
            "status": ArticleStatus.HARVESTED,
        }
    ]
    job_article_repo.create_batch(articles)

    mock_storage = MagicMock()

    with (
        patch.object(HarvesterStage, "run", return_value=1),
        patch.object(FetcherStage, "run", return_value=1),
        patch.object(ParserStage, "run", return_value=1),
        patch.object(NormalizerStage, "run", return_value=1),
        patch("app.pipeline.runner.settings.AUTO_CLEANUP_RAW_FILES", True),
        patch("app.pipeline.runner.settings.STORAGE_PREFIX", "raw"),
        patch("app.pipeline.storage.storage_service", mock_storage),
    ):
        result = run_pipeline_for_job(job_id)

    assert result["status"] == "COMPLETED"
    mock_storage.delete_prefix.assert_called_once_with(f"raw/{journal_id}/")


def test_runner_cancellation():
    job_id = str(uuid.uuid4())
    journal_id = str(uuid.uuid4())
    config_id = str(uuid.uuid4())

    journal_repo.create_with_id(journal_id, {"title": "Test Journal"})
    journal_config_repo.create_with_id(config_id, {"journal_id": journal_id, "target_articles": 5})

    job_repo.create_with_id(
        job_id,
        {
            "journal_id": journal_id,
            "configuration_id": config_id,
            "status": JobStatus.PENDING,
            "current_step": "QUEUED",
            "progress": 0.0,
        },
    )

    def mock_harvest_batch(job, needed, seen_dois, start_page=1, start_cursor=None):
        job_repo.update(job_id, {"status": JobStatus.CANCELLED})
        return [], seen_dois, start_page, start_cursor, False

    with (
        patch.object(HarvesterStage, "harvest_batch", side_effect=mock_harvest_batch),
    ):
        result = run_pipeline_for_job(job_id)

    assert result["status"] == "CANCELLED"
