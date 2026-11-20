from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.common.exceptions.http_exceptions import ConflictException
from app.core.config import settings
from app.db.repositories.job_article_repo import job_article_repo
from app.db.repositories.job_repo import job_repo
from app.db.repositories.journal_config_repo import journal_config_repo
from app.modules.journals.models import JobStatus
from app.modules.journals.services.job_service import JobService


@pytest.mark.parametrize("status", [JobStatus.PENDING, JobStatus.RUNNING])
def test_retry_failed_articles_rejects_active_job_without_mutation(status):
    job = SimpleNamespace(id="job-1", status=status)

    with (
        patch.object(job_repo, "get_by_id", return_value=job),
        patch.object(job_repo, "update") as update_job,
        patch.object(job_article_repo, "list_by_job") as list_articles,
        patch.object(settings, "LOCAL_MODE", True),
        patch("app.modules.journals.services.job_service.ensure_openalex_available") as check_network,
        pytest.raises(ConflictException, match="already queued or running"),
    ):
        JobService.retry_failed_articles("job-1")

    update_job.assert_not_called()
    list_articles.assert_not_called()
    check_network.assert_not_called()


def test_retry_failed_articles_rejects_completed_job_that_met_target():
    job = SimpleNamespace(id="job-1", status=JobStatus.COMPLETED, configuration_id="config-1")

    with (
        patch.object(job_repo, "get_by_id", return_value=job),
        patch.object(journal_config_repo, "get_by_id", return_value={"target_articles": 2}),
        patch.object(job_article_repo, "count_by_job_and_status", return_value=2),
        patch.object(job_article_repo, "list_by_job") as list_articles,
        patch.object(job_repo, "update") as update_job,
        pytest.raises(ConflictException, match="reached its normalized-paper target"),
    ):
        JobService.retry_failed_articles("job-1")

    list_articles.assert_not_called()
    update_job.assert_not_called()
