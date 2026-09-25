import pytest

from app.modules.nlp.extractors.spacy_manager import SpacyManager
from app.modules.nlp.extractors.voice_person import (
    _analyze_sentence_spacy,
    analyze_voice_and_person,
)


def test_spacy_manager_loads_model():
    nlp = SpacyManager.get_nlp()
    assert nlp is not None, "SpacyManager should load or initialize an NLP pipeline"
    # Kiểm tra NER đã được disable để tối ưu hiệu năng
    assert "ner" not in nlp.pipe_names


def test_spacy_dependency_passive_voice():
    nlp = SpacyManager.get_nlp()
    if nlp is None or "parser" not in nlp.pipe_names:
        pytest.skip("spaCy dependency parser is not available")

    doc = nlp("The proposed method was evaluated on 500 benchmark datasets.")
    is_we, is_passive, is_impersonal = _analyze_sentence_spacy(doc)
    assert is_passive is True, "Should detect passive voice via auxpass / aux:pass"
    assert is_we is False


def test_spacy_dependency_we_subject():
    nlp = SpacyManager.get_nlp()
    if nlp is None or "parser" not in nlp.pipe_names:
        pytest.skip("spaCy dependency parser is not available")

    doc = nlp("We propose a novel framework for tracking journal publication trends.")
    is_we, is_passive, is_impersonal = _analyze_sentence_spacy(doc)
    assert is_we is True, "Should detect 'we' as nominal subject (nsubj)"
    assert is_passive is False


def test_spacy_dependency_impersonal():
    nlp = SpacyManager.get_nlp()
    if nlp is None or "parser" not in nlp.pipe_names:
        pytest.skip("spaCy dependency parser is not available")

    doc = nlp("It is believed that deep learning models generalize well.")
    is_we, is_passive, is_impersonal = _analyze_sentence_spacy(doc)
    assert is_impersonal is True, "Should detect impersonal 'it' construction"


def test_voice_person_extractor_integration():
    sentences = [
        "We introduce an automated approach to academic analysis.",  # Active + We
        "The experiments were conducted using PostgreSQL and Redis.",  # Passive
        "It was observed that citation frequency increases over time.",  # Impersonal + Passive
        "Deep learning architectures achieve superior performance.",  # Active, Impersonal=0, We=0
    ]
    res = analyze_voice_and_person(sentences)

    assert 0.0 <= res["passive_share"] <= 1.0
    assert 0.0 <= res["active_share"] <= 1.0
    assert 0.0 <= res["we_subject_share"] <= 1.0
    assert 0.0 <= res["impersonal_share"] <= 1.0

    # Kiểm tra phân bố cơ bản
    assert res["we_subject_share"] >= 0.25
    assert res["passive_share"] >= 0.25
