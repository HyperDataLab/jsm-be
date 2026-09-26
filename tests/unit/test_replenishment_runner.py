import uuid
from unittest.mock import MagicMock, patch

from app.modules.journals.models import AnalysisJob, ArticleStatus, JobArticle, JobStatus
from app.pipeline.runner import run_pipeline_for_job
from app.pipeline.stages.fetcher import FetcherStage
from app.pipeline.stages.harvester import HarvesterStage
from app.pipeline.stages.normalizer import NormalizerStage
from app.pipeline.stages.parser import ParserStage


def test_runner_replenishment_on_failure():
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
    job.journal.title = "Test Replenish Journal"
    job.configuration = MagicMock()
    job.configuration.target_articles = 4  # Target: 4 clean articles

    mock_db = MagicMock()
    mock_db.get.return_value = job
    mock_db.scalars.return_value.all.return_value = []

    # Batch 1 returns 2 articles, Batch 2 returns 3 articles
    b1 = [
        JobArticle(
            id=uuid.uuid4(),
            job_id=job_id,
            journal_id=journal_id,
            doi=f"10.1000/b1_{i}",
            title=f"B1_{i}",
            status=ArticleStatus.HARVESTED,
        )
        for i in range(2)
    ]
    b2 = [
        JobArticle(
            id=uuid.uuid4(),
            job_id=job_id,
            journal_id=journal_id,
            doi=f"10.1000/b2_{i}",
            title=f"B2_{i}",
            status=ArticleStatus.HARVESTED,
        )
        for i in range(3)
    ]

    harvest_batches = [
        (b1, {"10.1000/b1_0", "10.1000/b1_1"}, 2, False),
        (
            b2,
            {"10.1000/b1_0", "10.1000/b1_1", "10.1000/b2_0", "10.1000/b2_1", "10.1000/b2_2"},
            3,
            False,
        ),
    ]

    call_count = 0

    def mock_harvest_batch(db, job, needed, seen_dois, start_page=1):
        nonlocal call_count
        res = harvest_batches[call_count]
        call_count += 1
        return res

    # In Batch 1, only 1 succeeds, 1 fails
    # In Batch 2, all 3 succeed
    norm_calls = 0

    def mock_normalize(db, job, articles=None):
        nonlocal norm_calls
        norm_calls += 1
        if norm_calls == 1:
            articles[0].status = ArticleStatus.NORMALIZED
            articles[1].status = ArticleStatus.FAILED
            return 1  # 1 clean
        else:
            for a in articles:
                a.status = ArticleStatus.NORMALIZED
            return len(articles)  # 3 clean

    with (
        patch("app.pipeline.runner.get_session_factory", return_value=lambda: mock_db),
        patch.object(HarvesterStage, "run", return_value=0),
        patch.object(HarvesterStage, "harvest_batch", side_effect=mock_harvest_batch),
        patch.object(FetcherStage, "run", return_value=2),
        patch.object(ParserStage, "run", return_value=2),
        patch.object(NormalizerStage, "run", side_effect=mock_normalize),
        patch("app.pipeline.runner.settings.PIPELINE_CHUNK_SIZE", 3),
        patch("app.pipeline.runner.settings.AUTO_CLEANUP_RAW_FILES", False),
    ):
        result = run_pipeline_for_job(str(job_id))

    assert result["status"] == "COMPLETED"
    assert result["normalized"] == 4  # 1 from batch 1 + 3 from batch 2
    assert job.status == JobStatus.COMPLETED
    assert job.progress == 100.0


def test_runner_max_budget_limit():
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
    job.journal.title = "Test Failure Journal"
    job.configuration = MagicMock()
    job.configuration.target_articles = 2  # Max budget = 4

    mock_db = MagicMock()
    mock_db.get.return_value = job
    mock_db.scalars.return_value.all.return_value = []

    # Batches of failed articles
    failed_articles = [
        JobArticle(
            id=uuid.uuid4(),
            job_id=job_id,
            journal_id=journal_id,
            doi=f"10.1000/err_{i}",
            title=f"Err_{i}",
            status=ArticleStatus.FAILED,
        )
        for i in range(2)
    ]

    with (
        patch("app.pipeline.runner.get_session_factory", return_value=lambda: mock_db),
        patch.object(HarvesterStage, "run", return_value=0),
        patch.object(
            HarvesterStage,
            "harvest_batch",
            return_value=(failed_articles, {a.doi for a in failed_articles}, 2, False),
        ),
        patch.object(FetcherStage, "run", return_value=0),
        patch.object(ParserStage, "run", return_value=0),
        patch.object(NormalizerStage, "run", return_value=0),
        patch("app.pipeline.runner.settings.PIPELINE_CHUNK_SIZE", 2),
        patch("app.pipeline.runner.settings.AUTO_CLEANUP_RAW_FILES", False),
    ):
        result = run_pipeline_for_job(str(job_id))

    assert result["status"] == "COMPLETED"
    assert job.status == JobStatus.FAILED
    assert "Đã thử tối đa" in job.error_message


def test_runner_source_exhaustion():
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
    job.journal.title = "Small Journal"
    job.configuration = MagicMock()
    job.configuration.target_articles = 100

    mock_db = MagicMock()
    mock_db.get.return_value = job
    mock_db.scalars.return_value.all.return_value = []

    # Journal only has 2 articles, then exhausted
    small_articles = [
        JobArticle(
            id=uuid.uuid4(),
            job_id=job_id,
            journal_id=journal_id,
            doi=f"10.1000/s_{i}",
            title=f"S_{i}",
            status=ArticleStatus.NORMALIZED,
        )
        for i in range(2)
    ]

    with (
        patch("app.pipeline.runner.get_session_factory", return_value=lambda: mock_db),
        patch.object(HarvesterStage, "run", return_value=0),
        patch.object(
            HarvesterStage,
            "harvest_batch",
            return_value=(small_articles, {"10.1000/s_0", "10.1000/s_1"}, 2, True),
        ),
        patch.object(FetcherStage, "run", return_value=2),
        patch.object(ParserStage, "run", return_value=2),
        patch.object(NormalizerStage, "run", return_value=2),
        patch("app.pipeline.runner.settings.PIPELINE_CHUNK_SIZE", 30),
        patch("app.pipeline.runner.settings.AUTO_CLEANUP_RAW_FILES", False),
    ):
        result = run_pipeline_for_job(str(job_id))

    assert result["status"] == "COMPLETED"
    assert result["normalized"] == 2
    assert "Cạn nguồn bài" in job.error_message
