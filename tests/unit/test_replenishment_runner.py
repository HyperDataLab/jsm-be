import uuid
from unittest.mock import patch

from app.db.repositories.base import FirestoreDocument
from app.db.repositories.job_repo import job_repo
from app.db.repositories.journal_config_repo import journal_config_repo
from app.db.repositories.journal_repo import journal_repo
from app.modules.journals.models import ArticleStatus, JobStatus
from app.pipeline.runner import run_pipeline_for_job
from app.pipeline.stages.fetcher import FetcherStage
from app.pipeline.stages.harvester import HarvesterStage
from app.pipeline.stages.normalizer import NormalizerStage
from app.pipeline.stages.parser import ParserStage


def test_runner_replenishment_on_failure():
    job_id = str(uuid.uuid4())
    journal_id = str(uuid.uuid4())
    config_id = str(uuid.uuid4())

    journal_repo.create_with_id(journal_id, {"title": "Test Replenish Journal"})
    journal_config_repo.create_with_id(config_id, {"journal_id": journal_id, "target_articles": 4})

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

    # Batch 1 returns 2 articles, Batch 2 returns 3 articles
    b1 = [
        FirestoreDocument(
            {
                "id": str(uuid.uuid4()),
                "job_id": job_id,
                "journal_id": journal_id,
                "doi": f"10.1000/b1_{i}",
                "title": f"B1_{i}",
                "status": ArticleStatus.HARVESTED,
            }
        )
        for i in range(2)
    ]
    b2 = [
        FirestoreDocument(
            {
                "id": str(uuid.uuid4()),
                "job_id": job_id,
                "journal_id": journal_id,
                "doi": f"10.1000/b2_{i}",
                "title": f"B2_{i}",
                "status": ArticleStatus.HARVESTED,
            }
        )
        for i in range(3)
    ]

    harvest_batches = [
        (b1, {"10.1000/b1_0", "10.1000/b1_1"}, 2, None, False),
        (
            b2,
            {"10.1000/b1_0", "10.1000/b1_1", "10.1000/b2_0", "10.1000/b2_1", "10.1000/b2_2"},
            3,
            None,
            False,
        ),
    ]

    call_count = 0

    def mock_harvest_batch(job, needed, seen_dois, start_page=1, start_cursor=None):
        nonlocal call_count
        res = harvest_batches[call_count]
        call_count += 1
        return res

    # In Batch 1, only 1 succeeds, 1 fails
    # In Batch 2, all 3 succeed
    norm_calls = 0

    def mock_normalize(job, articles=None, *args, **kwargs):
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
        patch.object(HarvesterStage, "run", return_value=0),
        patch.object(HarvesterStage, "harvest_batch", side_effect=mock_harvest_batch),
        patch.object(FetcherStage, "run", return_value=2),
        patch.object(ParserStage, "run", return_value=2),
        patch.object(NormalizerStage, "run", side_effect=mock_normalize),
        patch("app.pipeline.runner.settings.PIPELINE_CHUNK_SIZE", 3),
        patch("app.pipeline.runner.settings.AUTO_CLEANUP_RAW_FILES", False),
    ):
        result = run_pipeline_for_job(job_id)

    assert result["status"] == "COMPLETED"
    assert result["normalized"] == 4  # 1 from batch 1 + 3 from batch 2
    updated_job = job_repo.get(job_id)
    assert updated_job.status == JobStatus.COMPLETED
    assert updated_job.progress == 100.0


def test_runner_reports_failure_when_source_is_exhausted_before_target():
    job_id = str(uuid.uuid4())
    journal_id = str(uuid.uuid4())
    config_id = str(uuid.uuid4())

    journal_repo.create_with_id(journal_id, {"title": "Test Failure Journal"})
    journal_config_repo.create_with_id(config_id, {"journal_id": journal_id, "target_articles": 2})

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

    # Batches of failed articles
    failed_articles = [
        FirestoreDocument(
            {
                "id": str(uuid.uuid4()),
                "job_id": job_id,
                "journal_id": journal_id,
                "doi": f"10.1000/err_{i}",
                "title": f"Err_{i}",
                "status": ArticleStatus.FAILED,
            }
        )
        for i in range(2)
    ]

    with (
        patch.object(HarvesterStage, "run", return_value=0),
        patch.object(
            HarvesterStage,
            "harvest_batch",
            return_value=(failed_articles, {a.doi for a in failed_articles}, 2, None, True),
        ),
        patch.object(FetcherStage, "run", return_value=0),
        patch.object(ParserStage, "run", return_value=0),
        patch.object(NormalizerStage, "run", return_value=0),
        patch("app.pipeline.runner.settings.PIPELINE_CHUNK_SIZE", 2),
        patch("app.pipeline.runner.settings.AUTO_CLEANUP_RAW_FILES", False),
    ):
        result = run_pipeline_for_job(job_id)

    assert result["status"] == "FAILED"
    updated_job = job_repo.get(job_id)
    assert updated_job.status == JobStatus.FAILED
    assert "không còn bài khớp bộ lọc" in updated_job.error_message


def test_runner_keeps_replacing_candidates_until_target_is_reached():
    job_id = str(uuid.uuid4())
    journal_id = str(uuid.uuid4())
    config_id = str(uuid.uuid4())

    journal_repo.create_with_id(journal_id, {"title": "Long Replenishment Journal"})
    journal_config_repo.create_with_id(
        config_id, {"journal_id": journal_id, "target_articles": 2}
    )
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

    harvest_calls = 0
    normalizer_calls = 0

    def harvest_next(job, needed, seen_dois, start_page=1, start_cursor=None):
        nonlocal harvest_calls
        harvest_calls += 1
        doi = f"10.1000/candidate_{harvest_calls}"
        article = FirestoreDocument(
            {
                "id": str(uuid.uuid4()),
                "job_id": job_id,
                "journal_id": journal_id,
                "doi": doi,
                "title": f"Candidate {harvest_calls}",
                "status": ArticleStatus.HARVESTED,
            }
        )
        return [article], seen_dois | {doi}, start_page + 1, None, False

    def normalize_until_sixth_candidate(job, articles=None, *args, **kwargs):
        nonlocal normalizer_calls
        normalizer_calls += 1
        if normalizer_calls <= 4:
            return 0
        return 1

    with (
        patch.object(HarvesterStage, "run", return_value=0),
        patch.object(HarvesterStage, "harvest_batch", side_effect=harvest_next),
        patch.object(FetcherStage, "run", return_value=1),
        patch.object(ParserStage, "run", return_value=1),
        patch.object(NormalizerStage, "run", side_effect=normalize_until_sixth_candidate),
        patch("app.pipeline.runner.settings.PIPELINE_CHUNK_SIZE", 1),
        patch("app.pipeline.runner.settings.AUTO_CLEANUP_RAW_FILES", False),
    ):
        result = run_pipeline_for_job(job_id)

    assert harvest_calls == 6
    assert result["status"] == "COMPLETED"
    assert result["normalized"] == 2


def test_runner_source_exhaustion():
    job_id = str(uuid.uuid4())
    journal_id = str(uuid.uuid4())
    config_id = str(uuid.uuid4())

    journal_repo.create_with_id(journal_id, {"title": "Small Journal"})
    journal_config_repo.create_with_id(
        config_id, {"journal_id": journal_id, "target_articles": 100}
    )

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

    # Journal only has 2 articles, then exhausted
    small_articles = [
        FirestoreDocument(
            {
                "id": str(uuid.uuid4()),
                "job_id": job_id,
                "journal_id": journal_id,
                "doi": f"10.1000/s_{i}",
                "title": f"S_{i}",
                "status": ArticleStatus.NORMALIZED,
            }
        )
        for i in range(2)
    ]

    with (
        patch.object(HarvesterStage, "run", return_value=0),
        patch.object(
            HarvesterStage,
            "harvest_batch",
            return_value=(small_articles, {"10.1000/s_0", "10.1000/s_1"}, 2, None, True),
        ),
        patch.object(FetcherStage, "run", return_value=2),
        patch.object(ParserStage, "run", return_value=2),
        patch.object(NormalizerStage, "run", return_value=2),
        patch("app.pipeline.runner.settings.PIPELINE_CHUNK_SIZE", 30),
        patch("app.pipeline.runner.settings.AUTO_CLEANUP_RAW_FILES", False),
    ):
        result = run_pipeline_for_job(job_id)

    assert result["status"] == "FAILED"
    assert result["normalized"] == 2
    updated_job = job_repo.get(job_id)
    assert "OpenAlex không còn bài khớp bộ lọc" in updated_job.error_message
