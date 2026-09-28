import uuid
from unittest.mock import MagicMock, patch

from app.modules.journals.models import AnalysisJob, ArticleStatus, JobArticle, JobStatus
from app.pipeline.runner import run_pipeline_for_job
from app.pipeline.stages.fetcher import FetcherStage
from app.pipeline.stages.harvester import HarvesterStage
from app.pipeline.stages.normalizer import NormalizerStage
from app.pipeline.stages.parser import ParserStage


def test_runner_chunked_execution():
    job_id = uuid.uuid4()
    journal_id = uuid.uuid4()
    job = AnalysisJob(
        id=job_id,
        journal_id=journal_id,
        status=JobStatus.PENDING,
        current_step="QUEUED",
        progress=0.0,
    )
    job.journal = MagicMock()
    job.journal.title = "Test Journal"

    articles = [
        JobArticle(
            id=uuid.uuid4(),
            job_id=job_id,
            journal_id=journal_id,
            doi=f"10.1000/{i}",
            title=f"Article {i}",
            status=ArticleStatus.HARVESTED,
        )
        for i in range(5)
    ]

    mock_db = MagicMock()
    mock_db.get.return_value = job
    mock_db.scalars.return_value.all.return_value = articles

    chunks_processed_fetcher = []
    chunks_processed_parser = []
    chunks_processed_normalizer = []

    def mock_fetch(db, job, articles=None, max_workers=5):
        chunks_processed_fetcher.append(len(articles) if articles else 0)
        return len(articles) if articles else 0

    def mock_parse(db, job, articles=None):
        chunks_processed_parser.append(len(articles) if articles else 0)
        return len(articles) if articles else 0

    def mock_normalize(db, job, articles=None):
        chunks_processed_normalizer.append(len(articles) if articles else 0)
        return len(articles) if articles else 0

    with (
        patch("app.pipeline.runner.get_session_factory", return_value=lambda: mock_db),
        patch.object(HarvesterStage, "run", return_value=5),
        patch.object(FetcherStage, "run", side_effect=mock_fetch),
        patch.object(ParserStage, "run", side_effect=mock_parse),
        patch.object(NormalizerStage, "run", side_effect=mock_normalize),
        patch("app.pipeline.runner.settings.PIPELINE_CHUNK_SIZE", 2),
        patch("app.pipeline.runner.settings.PIPELINE_CONCURRENCY", 3),
        patch("app.pipeline.runner.settings.AUTO_CLEANUP_RAW_FILES", False),
    ):
        result = run_pipeline_for_job(str(job_id))

    assert result["status"] == "COMPLETED"
    assert result["harvested"] == 5
    assert result["fetched"] == 5
    assert result["parsed"] == 5
    assert result["normalized"] == 5

    # 5 articles with chunk_size 2 should yield chunks of sizes [2, 2, 1]
    assert chunks_processed_fetcher == [2, 2, 1]
    assert chunks_processed_parser == [2, 2, 1]
    assert chunks_processed_normalizer == [2, 2, 1]

    assert job.status == JobStatus.COMPLETED
    assert job.progress == 100.0
    assert job.current_step == "COMPLETED"


def test_runner_zero_disk_cleanup():
    job_id = uuid.uuid4()
    journal_id = uuid.uuid4()
    job = AnalysisJob(
        id=job_id,
        journal_id=journal_id,
        status=JobStatus.PENDING,
        current_step="QUEUED",
        progress=0.0,
    )
    job.journal = MagicMock()
    job.journal.title = "Test Journal"

    articles = [
        JobArticle(
            id=uuid.uuid4(),
            job_id=job_id,
            journal_id=journal_id,
            doi="10.1000/1",
            title="Article 1",
            status=ArticleStatus.HARVESTED,
        )
    ]

    mock_db = MagicMock()
    mock_db.get.return_value = job
    mock_db.scalars.return_value.all.return_value = articles
    mock_storage = MagicMock()

    with (
        patch("app.pipeline.runner.get_session_factory", return_value=lambda: mock_db),
        patch.object(HarvesterStage, "run", return_value=1),
        patch.object(FetcherStage, "run", return_value=1),
        patch.object(ParserStage, "run", return_value=1),
        patch.object(NormalizerStage, "run", return_value=1),
        patch("app.pipeline.runner.settings.AUTO_CLEANUP_RAW_FILES", True),
        patch("app.pipeline.runner.settings.STORAGE_PREFIX", "raw"),
        patch("app.pipeline.storage.storage_service", mock_storage),
    ):
        result = run_pipeline_for_job(str(job_id))

    assert result["status"] == "COMPLETED"
    mock_storage.delete_prefix.assert_called_once_with(f"raw/{journal_id}/")


def test_runner_cancellation():
    job_id = uuid.uuid4()
    journal_id = uuid.uuid4()
    job = AnalysisJob(
        id=job_id,
        journal_id=journal_id,
        status=JobStatus.PENDING,
        current_step="QUEUED",
        progress=0.0,
    )
    job.journal = MagicMock()
    job.journal.title = "Test Journal"

    mock_db = MagicMock()
    mock_db.get.return_value = job

    def mock_harvest(db, j):
        j.status = JobStatus.CANCELLED
        return 5

    with (
        patch("app.pipeline.runner.get_session_factory", return_value=lambda: mock_db),
        patch.object(HarvesterStage, "run", side_effect=mock_harvest),
    ):
        result = run_pipeline_for_job(str(job_id))

    assert result["status"] == "CANCELLED"
