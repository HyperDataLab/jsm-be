"""Integration tests for Admin Journal, Configuration, and Analysis Job REST APIs."""

import uuid
from unittest.mock import patch

from fastapi.testclient import TestClient


def test_health_check_endpoint(client: TestClient):
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "System Journal Miner" in data["system"]


def test_monitor_page_endpoint(client: TestClient):
    response = client.get("/monitor")
    assert response.status_code == 200


def test_journal_crud_and_job_lifecycle(client: TestClient):
    # 1. Import Journal
    unique_alex_id = f"https://openalex.org/S{uuid.uuid4().hex[:8]}"
    import_payload = {
        "openalex_id": unique_alex_id,
        "title": "IEEE Transactions on Software Engineering",
        "issn_l": "0098-5589",
        "issns": ["0098-5589", "1939-3520"],
        "publisher": "IEEE",
        "works_count": 4500,
        "cited_by_count": 95000,
    }
    res_import = client.post("/api/v1/admin/journals/import", json=import_payload)
    assert res_import.status_code == 201
    journal_data = res_import.json()["data"]
    journal_id = journal_data["id"]
    assert journal_data["title"] == "IEEE Transactions on Software Engineering"

    # 2. List Journals
    res_list = client.get("/api/v1/admin/journals")
    assert res_list.status_code == 200
    assert any(j["id"] == journal_id for j in res_list.json()["data"])

    # 3. Get Journal Details
    res_get = client.get(f"/api/v1/admin/journals/{journal_id}")
    assert res_get.status_code == 200
    assert res_get.json()["data"]["id"] == journal_id

    # 4. Create Journal Configuration
    config_payload = {
        "journal_id": journal_id,
        "domain": "Software Engineering",
        "year_from": 2020,
        "year_to": 2024,
        "target_articles": 50,
        "reference_corpus_name": "General Software Engineering",
        "is_active": True,
    }
    res_cfg = client.post("/api/v1/admin/configurations", json=config_payload)
    assert res_cfg.status_code == 201
    cfg_data = res_cfg.json()["data"]
    config_id = cfg_data["id"]
    assert cfg_data["year_from"] == 2020
    assert cfg_data["target_articles"] == 50

    # 5. List Configurations
    res_cfgs = client.get("/api/v1/admin/configurations")
    assert res_cfgs.status_code == 200
    assert any(c["id"] == config_id for c in res_cfgs.json()["data"])

    # 6. Get Configuration by ID
    res_get_cfg = client.get(f"/api/v1/admin/configurations/{config_id}")
    assert res_get_cfg.status_code == 200
    assert res_get_cfg.json()["data"]["id"] == config_id

    # 7. Update Configuration
    update_payload = {"target_articles": 75, "year_to": 2025}
    res_upd = client.put(f"/api/v1/admin/configurations/{config_id}", json=update_payload)
    assert res_upd.status_code == 200
    assert res_upd.json()["data"]["target_articles"] == 75

    # 8. Trigger Analysis Job
    with patch("app.modules.journals.services.job_service.get_pipeline_queue"):
        res_job = client.post(f"/api/v1/admin/configurations/{config_id}/trigger")
        assert res_job.status_code == 202, res_job.json()
        job_data = res_job.json()["data"]
        job_id = job_data["id"]
        assert job_data["status"] == "PENDING"

    # 9. List Analysis Jobs
    res_jobs = client.get("/api/v1/admin/analysis-jobs")
    assert res_jobs.status_code == 200
    assert any(j["id"] == job_id for j in res_jobs.json()["data"])

    # 10. Get Job Details & Metrics
    res_job_detail = client.get(f"/api/v1/admin/analysis-jobs/{job_id}")
    assert res_job_detail.status_code == 200

    res_metrics = client.get(f"/api/v1/admin/analysis-jobs/{job_id}/metrics")
    assert res_metrics.status_code == 200
    assert "harvested" in res_metrics.json()["data"]

    # 11. List Articles for Job
    res_arts = client.get(f"/api/v1/admin/analysis-jobs/{job_id}/articles")
    assert res_arts.status_code == 200

    # 12. Retry Failed Articles
    res_cancel = client.post(f"/api/v1/admin/analysis-jobs/{job_id}/cancel")
    assert res_cancel.status_code == 200
    res_retry = client.post(f"/api/v1/admin/analysis-jobs/{job_id}/retry")
    assert res_retry.status_code == 200

    # 13. Delete Configuration
    res_del = client.delete(f"/api/v1/admin/configurations/{config_id}")
    assert res_del.status_code == 200
