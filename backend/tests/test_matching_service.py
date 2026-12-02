import pytest
from app.services.matching_service import (
    _keyword_match_fallback,
    _scale_match_percentage,
    _find_matched_skills,
    match_profile_to_jobs,
)
from app.services.bm25 import bm25_scores


def test_keyword_match_fallback():
    profile = "Python SQL Docker"
    skills = ["Python", "SQL"]
    jobs = [{"title": "Data Engineer", "description": "Python developer with Docker and Kubernetes experience"}]
    results = _keyword_match_fallback(profile, skills, jobs)
    assert len(results) == 1
    assert 0 <= results[0].match_percentage <= 100


def test_keyword_match_no_overlap():
    profile = "React JavaScript CSS"
    skills = ["React", "CSS"]
    jobs = [{"title": "ML Engineer", "description": "Python machine learning tensorflow"}]
    results = _keyword_match_fallback(profile, skills, jobs)
    assert results[0].match_percentage < 30


def test_scale_match_percentage():
    val = _scale_match_percentage(0.5)
    assert 70 <= val <= 80


def test_scale_match_clamp_low():
    assert _scale_match_percentage(0.0) == 10
    assert _scale_match_percentage(-0.1) == 10


def test_scale_match_clamp_high():
    assert _scale_match_percentage(1.0) == 98


def test_exact_skill_boundaries():
    assert _find_matched_skills(["java", "sql", "spark"], "JavaScript, NoSQL and sparkling ideas") == []
    assert _find_matched_skills(["react", "python"], "React and Python developer") == ["react", "python"]


def test_bm25_retrieves_relevant_job():
    scores = bm25_scores("Python Spark data engineer", ["React frontend CSS", "Data engineer Python Spark pipelines"])
    assert scores[1] > scores[0]


def test_hybrid_fallback_explanation_has_components():
    jobs = [{"job_id": "de", "title": "Data Engineer", "description": "Python Spark SQL Kafka pipelines", "category": "Data Engineering"},
            {"job_id": "web", "title": "Frontend Developer", "description": "React CSS TypeScript", "category": "Software Engineering"}]
    ranked = match_profile_to_jobs("I am a data engineer with Python SQL Spark Kafka experience", jobs)
    assert ranked[0].job_id == "de"
    assert ranked[0].explanation.lexical_relevance > ranked[1].explanation.lexical_relevance
    assert ranked[0].explanation.semantic_relevance is None


def test_hybrid_semantic_branch(monkeypatch):
    import numpy as np
    import app.services.matching_service as matching
    monkeypatch.setattr(matching, "get_model", lambda: object())
    monkeypatch.setattr(matching, "generate_embedding", lambda text: np.array([1.0, 0.0]))
    monkeypatch.setattr(matching, "generate_embeddings_batch", lambda texts: np.array([[0.9, 0.1], [0.1, 0.9]]))
    monkeypatch.setattr(matching, "compute_similarity_batch", lambda profile, jobs: [0.9, 0.1])
    jobs = [{"job_id": "de", "title": "Data Engineer", "description": "Python Spark SQL Kafka pipelines", "category": "Data Engineering"},
            {"job_id": "web", "title": "Frontend Developer", "description": "React CSS TypeScript", "category": "Software Engineering"}]
    ranked = matching.match_profile_to_jobs("I am a data engineer with Python SQL Spark Kafka experience", jobs)
    assert ranked[0].job_id == "de"
    assert ranked[0].explanation.semantic_relevance == 90.0
