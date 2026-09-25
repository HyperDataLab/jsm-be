"""Integration tests for NLP Feature Extractor and Style Profile REST APIs."""

from fastapi.testclient import TestClient


def _create_sample_article(article_id: str = "art-001") -> dict:
    return {
        "article_id": article_id,
        "doi": f"10.1109/TSE.2024.{article_id}",
        "title": "A Systematic Study on Software Maintainability",
        "journal_id": "ieee-tse",
        "journal_name": "IEEE Transactions on Software Engineering",
        "publication_year": 2024,
        "authors": ["Alice Nguyen", "Bob Tran"],
        "sections": [
            {
                "type": "INTRO",
                "title": "1. Introduction",
                "original_title": "1. Introduction",
                "sentences": [
                    {
                        "sentence_id": "s001",
                        "text": "Software maintenance accounts for the majority of overall software lifecycle costs.",
                        "tokens": [
                            "Software",
                            "maintenance",
                            "accounts",
                            "for",
                            "the",
                            "majority",
                            "costs",
                        ],
                    },
                    {
                        "sentence_id": "s002",
                        "text": "However, existing static analysis tools frequently fail to identify complex architectural smells.",
                        "tokens": [
                            "However",
                            "existing",
                            "tools",
                            "fail",
                            "to",
                            "identify",
                            "smells",
                        ],
                    },
                    {
                        "sentence_id": "s003",
                        "text": "In this paper, we propose a graph neural network approach to automate smell refactoring.",
                        "tokens": [
                            "In",
                            "this",
                            "paper",
                            "we",
                            "propose",
                            "a",
                            "graph",
                            "approach",
                        ],
                    },
                ],
            },
            {
                "type": "DISC",
                "title": "4. Discussion",
                "original_title": "4. Discussion",
                "sentences": [
                    {
                        "sentence_id": "s004",
                        "text": "Our empirical evaluation clearly indicates that precision surpasses traditional baselines by 12 percent.",
                        "tokens": [
                            "Our",
                            "evaluation",
                            "indicates",
                            "precision",
                            "surpasses",
                            "baselines",
                        ],
                    },
                    {
                        "sentence_id": "s005",
                        "text": "One primary limitation of our study is the restriction to open source Java repositories.",
                        "tokens": [
                            "One",
                            "primary",
                            "limitation",
                            "is",
                            "restriction",
                            "to",
                            "Java",
                        ],
                    },
                ],
            },
        ],
    }


def test_extract_features_api(client: TestClient):
    payload = _create_sample_article()
    response = client.post("/api/v1/nlp/extract-features", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["article_id"] == "art-001"
    assert "INTRO" in data["sections"]
    intro_feats = data["sections"]["INTRO"]
    assert intro_feats["total_sentences"] == 3
    assert "sentence_length" in intro_feats
    assert "p50" in intro_feats["sentence_length"]
    assert "we_subject_share" in intro_feats
    assert "hedge_rate_per_1k" in intro_feats
    assert len(intro_feats["rhetorical_moves"]) == 3


def test_build_profile_api(client: TestClient):
    payload = {
        "journal_id": "ieee-tse",
        "journal_name": "IEEE Transactions on Software Engineering",
        "articles": [_create_sample_article("art-001"), _create_sample_article("art-002")],
    }
    response = client.post("/api/v1/nlp/build-profile", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["journal_id"] == "ieee-tse"
    assert data["total_articles_analyzed"] == 2
    assert "sections" in data
    assert "INTRO" in data["sections"]


def test_build_profile_empty_articles(client: TestClient):
    payload = {"journal_id": "ieee-tse", "articles": []}
    response = client.post("/api/v1/nlp/build-profile", json=payload)
    assert response.status_code == 400
