"""Integration tests for Rhetorical Move AI Classifier REST APIs."""

from fastapi.testclient import TestClient


def test_predict_single_sentence(client: TestClient):
    payload = {
        "text": "In this paper, we propose a novel transformer-based framework for code generation."
    }
    response = client.post("/api/v1/rhetorical-moves/predict", json=payload)
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    data = body["data"]
    assert "predicted_move" in data
    assert data["predicted_move"] in [
        "BACKGROUND",
        "COMPARISON",
        "CONCLUSION",
        "CONTRIBUTION",
        "GAP",
        "INTERPRETATION",
        "LIMITATION",
        "METHOD",
        "OTHER",
        "PURPOSE",
        "RESULT",
    ]
    assert 0.0 <= data["confidence"] <= 1.0
    assert len(data["top_candidates"]) > 0


def test_predict_batch_sentences(client: TestClient):
    payload = {
        "sentences": [
            "Recent advancements in large language models have transformed software engineering.",
            "However, existing methods fail to capture long-range semantic dependencies.",
            "Experimental results show that our model achieves a 15% improvement over the baseline.",
        ]
    }
    response = client.post("/api/v1/rhetorical-moves/predict-batch", json=payload)
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    data = body["data"]
    assert data["total"] == 3
    assert len(data["predictions"]) == 3
    for pred in data["predictions"]:
        assert "predicted_move" in pred
        assert 0.0 <= pred["confidence"] <= 1.0


def test_predict_batch_empty_sentences(client: TestClient):
    payload: dict[str, list[str]] = {"sentences": []}
    response = client.post("/api/v1/rhetorical-moves/predict-batch", json=payload)
    assert response.status_code in [400, 422]


def test_get_model_info(client: TestClient):
    response = client.get("/api/v1/rhetorical-moves/info")
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    data = body["data"]
    assert len(data["classes"]) == 11
    assert "CONTRIBUTION" in data["classes"]
    assert "GAP" in data["classes"]
    assert "BACKGROUND" in data["classes"]
