import uuid
from unittest.mock import MagicMock, patch

from app.pipeline.stages.harvester import HarvesterStage


def test_harvester_harvest_batch_basic():
    job_id = str(uuid.uuid4())
    journal_id = str(uuid.uuid4())
    mock_job = MagicMock()
    mock_job.id = job_id
    mock_job.journal.id = journal_id
    mock_job.journal.openalex_id = "https://openalex.org/S12345"
    mock_job.journal.issn_l = None
    mock_job.configuration.year_from = 2021
    mock_job.configuration.year_to = 2024

    mock_results_page1 = [
        {
            "doi": f"10.1000/{i}",
            "title": f"Research Article {i}",
            "type": "article",
            "publication_year": 2022,
            "best_oa_location": {"pdf_url": f"https://oa.org/{i}.pdf", "license": "cc-by"},
        }
        for i in range(1, 6)
    ]

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"results": mock_results_page1}

    with (
        patch("app.pipeline.stages.harvester.settings.OPENALEX_API_KEY", None),
        patch("httpx.Client.get", return_value=mock_resp),
    ):
        batch, seen, next_page, next_cursor, is_exhausted = HarvesterStage.harvest_batch(
            job=mock_job,
            needed=3,
            seen_dois=set(),
            start_page=1,
        )

        # The complete OpenAlex page is persisted and returned; the runner takes
        # only the next processing chunk and keeps the overflow queued.
        assert len(batch) == 5
        assert len(seen) == 5
        assert next_page == 2
        assert next_cursor is None
        assert is_exhausted is False


def test_harvester_harvest_batch_seen_dois():
    job_id = str(uuid.uuid4())
    journal_id = str(uuid.uuid4())
    mock_job = MagicMock()
    mock_job.id = job_id
    mock_job.journal.id = journal_id
    mock_job.journal.openalex_id = "https://openalex.org/S12345"
    mock_job.journal.issn_l = None
    mock_job.configuration.year_from = 2021
    mock_job.configuration.year_to = 2024

    mock_results = [
        {
            "doi": "10.1000/1",  # Already seen
            "title": "Old Article 1",
            "type": "article",
        },
        {
            "doi": "10.1000/2",  # New
            "title": "New Article 2",
            "type": "article",
        },
    ]

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"results": mock_results}

    with patch("httpx.Client.get", return_value=mock_resp):
        batch, seen, next_page, next_cursor, is_exhausted = HarvesterStage.harvest_batch(
            job=mock_job,
            needed=2,
            seen_dois={"10.1000/1"},
            start_page=1,
            max_page_limit=1,
        )

        assert len(batch) == 1
        assert "10.1000/2" in seen
        assert "10.1000/1" in seen
        assert next_cursor is None


def test_harvester_uses_openalex_cursor_when_api_key_is_configured():
    mock_job = MagicMock()
    mock_job.id = str(uuid.uuid4())
    mock_job.journal.id = str(uuid.uuid4())
    mock_job.journal.openalex_id = "https://openalex.org/S12345"
    mock_job.journal.issn_l = None
    mock_job.configuration.year_from = 2021
    mock_job.configuration.year_to = 2024

    mock_resp = MagicMock()
    mock_resp.json.return_value = {
        "meta": {"next_cursor": "cursor-next"},
        "results": [
            {
                "doi": "10.1000/cursor-1",
                "title": "Cursor Research Article",
                "type": "article",
            }
        ],
    }

    with (
        patch("app.pipeline.stages.harvester.settings.OPENALEX_API_KEY", "test-key"),
        patch("httpx.Client.get", return_value=mock_resp) as get,
    ):
        batch, _, next_page, next_cursor, is_exhausted = HarvesterStage.harvest_batch(
            job=mock_job,
            needed=1,
            seen_dois=set(),
            start_page=1,
        )

    assert len(batch) == 1
    assert next_page == 2
    assert next_cursor == "cursor-next"
    assert is_exhausted is False
    assert get.call_args.kwargs["params"]["cursor"] == "*"
